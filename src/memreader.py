"""Reads what a match shows from the official StarCraft II's memory.

Read only (ReadProcessMemory), nothing is written to the game, and only what
the game draws for you: the things on the map that are drawn (your units,
enemies in sight, enemy buildings as you last saw them, minerals, rocks),
the camera, the clock and the top bar's texts. Nothing hidden by the fog
and none of the game's protected simulation data. Found with the bot API's
offline copy of the same game program (see docs/memory-notes.md, tools/).

Build 5.0.17 (Base98745) layout:
  drawn thing ("actor"): its first qword is exe+0x2e89598 (its type); E = actor + 0x40:
    E+0x00 x, y, z, 1.0 (floats)    E+0x118 -> +0xf0 -> model file name
    E+0x350 whose it is, as the game colours it for you (not a player number):
      0x10 neutral, 0x20 your unit, 0x30 enemy unit, 0x40 your building,
      0x50 enemy building (tested with four players)
    actor+0xa9 non-zero: shown; 0 while the fog hides it. The game keeps the
      enemy's things in memory in the fog too: those are never reported
      (that would be a map hack); enemy buildings are remembered where they
      were last shown, as the game itself draws them
  they sit in small heap areas (64 KB to 1 MB), about 50 MB in all: those
    areas are found once, read whole each refresh (about 0.03 s), and new
    areas are looked for every few seconds
  camera: an object of type exe+0x2d589f8; its +0x48 is x, y (one of two
    such objects; the other stays 0, 0)
  game clock (loops, 22.4 a second): u32 at exe+0x571d398 (also +0x3904e50,
    +0x5708f44)
  top bar: five text holders 0xc0 apart (minerals, gas, two custom, supply),
    reached by paths tested in two different games (UI_PATHS)
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import struct
import threading
import time

import paths
from log import log

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
PROCESS_VM_READ, PROCESS_QUERY_INFORMATION = 0x10, 0x400
MEM_COMMIT, MEM_PRIVATE = 0x1000, 0x20000
READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD), ("Protect", wt.DWORD),
                ("Type", wt.DWORD)]


class MODULEINFO(ctypes.Structure):
    _fields_ = [("base", ctypes.c_void_p), ("size", wt.DWORD), ("entry", ctypes.c_void_p)]


kernel32.OpenProcess.restype = wt.HANDLE
kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_size_t)]
kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]

CAM_TYPE = 0x2d589f8
CAM_AT = 0x48
ACTOR_TYPE = 0x2e89598
LOOPS = (0x571d398, 0x3904e50, 0x5708f44)
ONE = struct.pack("<f", 1.0)
OBJ_SIZE = 0x40 + 0x358
SMALL = 0x100000          # heap areas the drawn things are in are at most this big
UI_PATHS = [
    (0x56fe2e0, 0x30, 0x110, 0x28), (0x56fe2c8, 0x48, 0x110, 0x28), (0x57113f8, 0x328, 0x1d8, 0x28),
    (0x568ebf0, 0x328, 0x1d8, 0x28), (0x56fe050, 0x328, 0x1d8, 0x28), (0x568efc8, 0x48, 0x110, 0x28),
    (0x5711348, 0x328, 0x1d8, 0x28), (0x568eb80, 0x328, 0x1d8, 0x28),
]
# The selected unit's panel (bottom middle): paths to the panel object, found
# with tools/selpanel.py and tested in a fresh game on another map
# (tools/selpaths.py). Its label frames: +0x138 shields, +0x140 health,
# +0x148 energy; a frame's text object at +0x1d8, the text holder 0x28 into it;
# flags at +0x48: 0x01 the label shown, 0x20 the one-unit panel shown (not
# for a group). The text objects are 0xc0 apart: the name 4 before health,
# the attributes ("Light - Biological - Mechanical") 7 before.
PANEL_PATHS = [(0x402c608, 0x3b0), (0x402c7a0, 0x320), (0x4040490, 0x8)]
PANEL_FRAMES = (("health", 0x140), ("shields", 0x138), ("energy", 0x148))
# The command card: 15 frames of this type named CommandButton00..14 (5 across,
# 3 down), found in the small heap areas (tools/cardbuttons.py). A frame's
# +0x48 flags: 0x21 shown, 0x02 it has a button. Its slot at +0x380: +0x0 ->
# the button (id at +0x20, "SCV", "TerranBuild"), +0x10 -> the ability
# ("CommandCenterTrain"), +0xf0 -> the unit. +0x3cc bit 0x40: greyed out (a
# requirement missing; tools/carddisabled.py).
CARD_TYPE = 0x2d83090
CARD_SLOT = 0x380
CARD_NAMES = tuple(f"CommandButton{k:02d}" for k in range(15))
# The top bar's numbers: label frames of this type (tools/topbarframes.py),
# their text object at +0x1d8, the text holder 0x28 into it. The static
# UI_PATHS held in offline games but not in one started from the menus.
LABEL_TYPE = 0x2dc5280
BAR_NAMES = ("ResourceLabel0", "ResourceLabel1", "ResourceLabel2", "ResourceLabel3", "SupplyLabel")
SWEEP_PARTS = 8           # a search reads new areas and 1/8 of the others again
LOOP_SECONDS = 1 / 22.4
BUILD = "Base98745"       # the game build these places were found in
# Thing.owner, from your side (the bot API's alliance numbers).
SELF, ALLY, NEUTRAL, ENEMY = 1, 2, 3, 4
SIDES = {1: NEUTRAL, 2: SELF, 3: ENEMY, 4: SELF, 5: ENEMY}
NEUTRAL_KINDS = {"XelNagaTower"}
# Models the spawn run did not see (maps use many variants): by how they start.
MODEL_FAMILIES = [
    ("crystals", "MineralField"), ("highyieldmineralfield", "RichMineralField"),
    ("purifier_highyieldmineral", "RichMineralField"), ("labminerals", "LabMineralField"),
    ("battlestation_mineralfield", "MineralField"), ("purifier_mineralfield", "MineralField"),
    ("vespenegeyser", "VespeneGeyser"), ("geyser_highyield", "RichVespeneGeyser"),
    ("spaceplatformgeyser", "SpacePlatformGeyser"), ("protossvespenegeyser", "ProtossVespeneGeyser"),
    ("purifier_vespene_geyser", "PurifierVespeneGeyser"), ("shakuras_vespenegeyser", "ShakurasVespeneGeyser"),
    ("destructiblerock", "DestructibleRock6x6"), ("destructibledebris", "DestructibleDebris6x6"),
    ("destructibleice", "DestructibleIce6x6"), ("destructiblecitydebris", "DestructibleCityDebris6x6"),
    ("collapsiblerocktower", "CollapsibleRockTowerDiagonal"),
    ("collapsibleterrantower", "CollapsibleTerranTowerDiagonal"),
    ("unbuildable", "UnbuildableRocksDestructible"), ("xelnagatower", "XelNagaTower"),
]


def _ok(p):
    return 0x10000 < p < 0x7FFFFFFFFFFF


def _on_grid(x, fx, y, fy):
    return abs((x - fx) % 1.0) < 0.01 and abs((y - fy) % 1.0) < 0.01


def load_models():
    """(model file -> kind, kind -> (is structure, race)), from data/models.json."""
    for path in (paths.resource("data", "models.json"), paths.data("models.json")):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            return d["models"], {k: tuple(v) for k, v in d["kinds"].items()}
    return {}, {}


class Thing:
    """One drawn thing on the map."""
    __slots__ = ("tag", "x", "y", "z", "model", "kind", "owner", "shown")

    def __init__(self, tag, x, y, z, model, kind, owner, shown=True):
        self.tag, self.x, self.y, self.z = tag, x, y, z
        self.model, self.kind, self.owner, self.shown = model, kind, owner, shown

    def __repr__(self):
        return f"{self.kind or self.model} p{self.owner} {self.x:.1f},{self.y:.1f}"


class GameMemory:
    def __init__(self, pid):
        self.pid = pid
        self.h = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not self.h:
            raise OSError(f"cannot open the game ({ctypes.get_last_error()})")
        self.lo, self.hi = self._module()
        self.build = self._build()
        self.models, self.kinds = load_models()
        self.names = {}          # model object address -> file name
        self.camera_at = None    # address of the camera's x, y
        self.areas = {}          # heap areas holding drawn things: base -> size
        self.looked = set()      # (base, size) of small areas already searched
        self.ui_path = None
        self.panel_path = None
        # Interface frames found by type and name: name -> {address: None}, every
        # copy seen (a game that went through the menus can hold old copies;
        # the one shown is used, dead ones are dropped when read).
        self.frames = {}
        self.sweep = 0           # which share of the old areas the next search reads again
        self.scanning = False
        self.scanned = 0.0
        self._lock = threading.Lock()

    def close(self):
        if self.h:
            kernel32.CloseHandle(self.h)
            self.h = None

    def alive(self):
        code = wt.DWORD()
        return bool(self.h) and kernel32.GetExitCodeProcess(self.h, ctypes.byref(code)) and code.value == 259

    # ---- reading

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        if kernel32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got)):
            return buf.raw[:got.value]
        return b""

    def q(self, addr):
        b = self.read(addr, 8)
        return struct.unpack("<Q", b)[0] if len(b) == 8 else 0

    def u32(self, addr):
        b = self.read(addr, 4)
        return struct.unpack("<I", b)[0] if len(b) == 4 else 0

    def text(self, p):
        """A game string object: length * 4 + 1 at +0x18, 0x81 at +0x1c, text at +0x20."""
        if not _ok(p):
            return None
        b = self.read(p, 0x80)
        if len(b) < 0x24 or b[0x1c:0x20] != b"\x81\0\0\0":
            return None
        n = (struct.unpack_from("<I", b, 0x18)[0] - 1) // 4
        if n > 0x60:
            b += self.read(p + 0x80, n - 0x60)
        return b[0x20:0x20 + n].decode("utf-8", "replace")

    def follow(self, path):
        p = self.lo + path[0]
        for o in path[1:]:
            v = self.q(p)
            if not _ok(v):
                return None
            p = v + o
        return p

    def _build(self):
        """The game's build folder ("Base98745"), from the program's path."""
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(self.h, 0, buf, ctypes.byref(size)):
            parts = buf.value.replace("/", "\\").split("\\")
            return next((p for p in parts if p.startswith("Base")), "")
        return ""

    def _module(self):
        mods = (ctypes.c_void_p * 1024)()
        need = wt.DWORD()
        psapi.EnumProcessModulesEx(self.h, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
        for m in mods[:need.value // 8]:
            buf = ctypes.create_unicode_buffer(260)
            psapi.GetModuleBaseNameW(self.h, ctypes.c_void_p(m), buf, 260)
            if buf.value.lower() == "sc2_x64.exe":
                mi = MODULEINFO()
                psapi.GetModuleInformation(self.h, ctypes.c_void_p(m), ctypes.byref(mi), ctypes.sizeof(mi))
                return mi.base, mi.base + mi.size
        raise OSError("SC2_x64.exe not found in the game process")

    # ---- small things, read every time

    def loop(self):
        """The game clock in loops (0 outside a match)."""
        values = [self.u32(self.lo + off) for off in LOOPS]
        values.sort()
        return values[1]           # two of three agree

    def seconds(self):
        return int(self.loop() * LOOP_SECONDS)

    def frames_of(self, name, size, vt):
        """[(address, its first `size` bytes)] of the live frames called `name`."""
        cands = self.frames.get(name)
        out = []
        for f in list(cands or ()):
            b = self.read(f, size)
            if len(b) < size or struct.unpack_from("<Q", b)[0] != vt:
                cands.pop(f, None)                # freed: the interface was made again
                continue
            out.append((f, b))
        return out

    def frame(self, name, size, vt):
        """(address, bytes) of the live frame called `name`, the shown one if
        there are several (the last found wins a tie); None when none is found."""
        best, best_rank = None, None
        for f, b in self.frames_of(name, size, vt):
            rank = (b[0x48] & 0x21 == 0x21, bool(b[0x48] & 0x01))
            if best is None or rank >= best_rank:
                best, best_rank = (f, b), rank
        return best

    def label_text(self, name):
        """The text of the top bar's label `name`: of the copies (an unused one
        stays empty), the one with text, the drawn one (flag 0x20) first."""
        best = None
        for f, b in self.frames_of(name, 0x1e0, self.lo + LABEL_TYPE):
            t = struct.unpack_from("<Q", b, 0x1d8)[0]
            text = re.sub(r"<[^>]*>", "", self.text(self.q(t + 0x28)) or "") if _ok(t) else ""
            rank = (bool(text), bool(b[0x48] & 0x20))
            if text and (best is None or rank > best[0]):
                best = (rank, text)
        return best[1] if best else None

    def top_bar(self):
        """[minerals, gas, custom, custom, supply] as the top bar shows them, or None."""
        texts = [self.label_text(n) for n in BAR_NAMES]
        if texts[0] and texts[4] and "/" in texts[4]:
            return [t or "0" for t in texts]
        order =([self.ui_path] if self.ui_path else []) + [p for p in UI_PATHS if p != self.ui_path]
        for path in order:
            a = self.follow(path)
            if a is None:
                continue
            texts = [self.text(self.q(a + k * 0xc0)) for k in range(5)]
            if texts[0] is not None and texts[4] and "/" in texts[4]:
                self.ui_path = path
                return texts
        return None

    def selection(self):
        """The selected unit's panel as the game shows it: {"name", "health",
        "shields", "energy", "attributes"} (only the labels shown), {"group": True}
        when the panel shows a group, {} with nothing selected, or None when
        not found."""
        order = ([self.panel_path] if self.panel_path else []) + [
            p for p in PANEL_PATHS if p != self.panel_path]
        for path in order:
            a = self.follow(path)
            panel = self.q(a) if a else 0
            if not _ok(panel):
                continue
            frame = self.q(panel + 0x140)
            if not _ok(frame):
                continue
            holder = self.q(frame + 0x1d8)
            if not _ok(holder):
                continue
            holder += 0x28
            health = self.text(self.q(holder))
            if health is None or (health and "/" not in health):
                continue
            self.panel_path = path
            flags = self.read(frame + 0x48, 1)
            if not flags or not flags[0] & 0x20:
                # the panel object's +0x188: 0 one unit, 1 a group, 8 nothing selected
                g = self.read(panel + 0x188, 1)
                return {"group": True} if g and g[0] & 1 else {}
            out = {"name": self.text(self.q(holder - 4 * 0xc0)) or "",
                   "attributes": self.text(self.q(holder - 7 * 0xc0)) or ""}
            for what, off in PANEL_FRAMES:
                f = frame if off == 0x140 else self.q(panel + off)
                if not _ok(f):
                    continue
                fl = self.read(f + 0x48, 1)
                if fl and fl[0] & 0x21 == 0x21:
                    t = self.q(f + 0x1d8)
                    out[what] = self.text(self.q(t + 0x28)) if _ok(t) else None
            # the game colours the numbers: <c val="16E500">45</c> / 45
            return {k: re.sub(r"<[^>]*>", "", v) if isinstance(v, str) else v for k, v in out.items()}
        return None

    def _id_at(self, p):
        v = self.q(p)
        return self.text(self.q(v + 0x20)) if _ok(v) else None

    def card(self):
        """The command card as shown: [(number 0..14, button id, ability id,
        usable)], or None when its frames are not found (yet)."""
        vt = self.lo + CARD_TYPE
        out, found = [], 0
        for k, name in enumerate(CARD_NAMES):
            got = self.frame(name, CARD_SLOT + 0x50, vt)
            if got is None:
                continue
            found += 1
            f, b = got
            if b[0x48] & 0x23 != 0x23:
                continue
            bid = self._id_at(f + CARD_SLOT)
            if not bid:
                continue
            out.append((k, bid, self._id_at(f + CARD_SLOT + 0x10), not b[0x3cc] & 0x40))
        return out if found else None

    @property
    def card_frames(self):
        """Button number -> a frame found for it (tests)."""
        return {k: next(iter(self.frames[n])) for k, n in enumerate(CARD_NAMES) if self.frames.get(n)}

    def camera(self):
        if self.camera_at is None:
            return None
        b = self.read(self.camera_at, 8)
        if len(b) < 8:
            return None
        x, y = struct.unpack("<ff", b)
        return (x, y) if 0 < x < 1024 and 0 < y < 1024 else None

    # ---- searching: the camera object, and the heap areas with drawn things

    def ready(self):
        return self.camera_at is not None and bool(self.areas)

    def _small_areas(self):
        """[(base, size)] of the game's small private read-write heap areas."""
        out, addr, mbi = [], 0, MBI()
        while kernel32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            addr = base + size
            if (mbi.State == MEM_COMMIT and mbi.Type == MEM_PRIVATE and (mbi.Protect & 0xFF) == 0x04
                    and size <= SMALL):
                out.append((base, size))
            if addr >= 0x7FFFFFFFFFFF:
                break
        return out

    def _note_frames(self, a, base, vt, names):
        import numpy as np
        for k in np.nonzero(a == vt)[0]:
            f = base + int(k) * 8
            name = self.text(self.q(self.q(f + 8) + 0x58))
            if name in names:
                self.frames.setdefault(name, {}).pop(f, None)
                self.frames[name][f] = None       # the newest last

    def search(self, again=False):
        """Search the small heap areas for drawn things, the command card and
        the top bar's labels, and the camera object if not found yet: all
        areas when `again`, else the new ones and one share of the others (so
        every area is looked at again over SWEEP_PARTS searches, and one
        search stays short: the full one reads about a gigabyte)."""
        import numpy as np
        t = time.monotonic()
        vt, cam_vt = self.lo + ACTOR_TYPE, self.lo + CAM_TYPE
        card_vt, label_vt = self.lo + CARD_TYPE, self.lo + LABEL_TYPE
        want_labels = self.label_text(BAR_NAMES[0]) is None or self.label_text(BAR_NAMES[4]) is None
        areas = self._small_areas()
        if again:
            todo = areas
        else:
            self.sweep = (self.sweep + 1) % SWEEP_PARTS
            todo = [a for i, a in enumerate(areas) if a not in self.looked or i % SWEEP_PARTS == self.sweep]
        found, total, fresh = 0, 0, 0
        for base, size in todo:
            data = self.read(base, size)
            new = (base, size) not in self.looked
            fresh += new
            self.looked.add((base, size))
            if not data:
                continue
            total += len(data)
            a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            n = int(np.count_nonzero(a == vt))
            if n:
                self.areas[base] = size
                found += n
            else:
                self.areas.pop(base, None)
            self._note_frames(a, base, card_vt, CARD_NAMES)
            if want_labels or new:
                self._note_frames(a, base, label_vt, BAR_NAMES)
            if self.camera_at is None:
                for k in np.nonzero(a == cam_vt)[0]:
                    i = int(k) * 8 + CAM_AT
                    if i + 8 <= len(data):
                        x, y = struct.unpack_from("<ff", data, i)
                        if 1 < x < 1024 and 1 < y < 1024:
                            self.camera_at = base + i
        # Areas given back to Windows are gone.
        live = set(areas)
        self.looked &= live
        for base in [b for b, s in self.areas.items() if (b, s) not in live]:
            del self.areas[base]
        if self.camera_at is None:
            self._find_camera_big()
        if again or fresh > 50 or self.sweep == 0:
            copies = {n: len(v) for n, v in self.frames.items() if len(v) != 1}
            log(f"MEM searched {len(todo)} areas ({fresh} new), {total / 1e6:.0f} MB, in "
                f"{time.monotonic() - t:.2f} s: {found} drawn things; {len(self.areas)} areas hold them; "
                f"camera {hex(self.camera_at) if self.camera_at else None}; frames {len(self.frames)} "
                f"of {len(CARD_NAMES) + len(BAR_NAMES)}{', copies ' + str(copies) if copies else ''}")

    def _find_camera_big(self):
        """The camera object, when it is not in a small area: every private area."""
        import numpy as np
        cam_vt = self.lo + CAM_TYPE
        addr, mbi = 0, MBI()
        while kernel32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            addr = base + size
            if (mbi.State == MEM_COMMIT and mbi.Type == MEM_PRIVATE and (mbi.Protect & 0xFF) == 0x04
                    and size > SMALL):
                for off in range(0, size, 64 << 20):
                    data = self.read(base + off, min(64 << 20, size - off))
                    a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
                    for k in np.nonzero(a == cam_vt)[0]:
                        i = int(k) * 8 + CAM_AT
                        if i + 8 <= len(data):
                            x, y = struct.unpack_from("<ff", data, i)
                            if 1 < x < 1024 and 1 < y < 1024:
                                self.camera_at = base + off + i
                                return
            if addr >= 0x7FFFFFFFFFFF:
                break

    def forget(self):
        """A new match: search everything again."""
        self.camera_at = None
        self.areas.clear()
        self.looked.clear()
        self.names.clear()
        self.frames.clear()

    # ---- the drawn things

    def model_of(self, p):
        name = self.names.get(p)
        if name is None:
            name = ""
            p2 = self.q(p + 0xf0)
            if _ok(p2):
                b = self.read(p2, 80)
                end = b.find(b"\0")
                try:
                    s = b[:end].decode("ascii")
                    name = s if s.endswith(".m3") else ""
                except UnicodeDecodeError:
                    pass
            self.names[p] = name
        return name

    def things(self, every=False):
        """The drawn things: [Thing]. Only units, buildings, resources and map
        objects the model table knows, unless `every`."""
        import numpy as np
        vt = self.lo + ACTOR_TYPE
        out = []
        for base, size in list(self.areas.items()):
            data = self.read(base, size)
            if not data:
                continue
            a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            for k in np.nonzero(a == vt)[0]:
                i = int(k) * 8
                obj = data[i:i + OBJ_SIZE]
                if len(obj) < OBJ_SIZE:
                    obj = self.read(base + i, OBJ_SIZE)
                    if len(obj) < OBJ_SIZE:
                        continue
                if obj[0x4c:0x50] != ONE or not self._alive(obj, base + i):
                    continue
                mp = struct.unpack_from("<Q", obj, 0x40 + 0x118)[0]
                if not _ok(mp):
                    continue
                model = self.model_of(mp)
                kind = self.kind_of(model)
                if kind is None and not every:
                    continue
                x, y, z = struct.unpack_from("<fff", obj, 0x40)
                if not (0 < x < 1024 and 0 < y < 1024):
                    continue          # not on the map (the portrait in the interface)
                owner = SIDES.get(obj[0x40 + 0x350] >> 4, ALLY)
                if kind in NEUTRAL_KINDS:
                    owner = NEUTRAL
                shown = obj[0xa9] != 0
                if owner == ENEMY and not shown and not every:
                    continue          # in the fog: the game does not show it, nor does the mod
                out.append(Thing(base + i, x, y, z, model, kind, owner, shown))
        if every:
            return out
        # A geyser or mineral field is drawn as several pieces at one place; maps
        # also have crystals and geysers that are only decoration, off the grid
        # the real ones stand on (a mineral field at x.0, y.5, a geyser at x.5, y.5).
        seen, unique = set(), []
        for t in out:
            if t.owner == NEUTRAL and t.kind:
                if "MineralField" in t.kind and not _on_grid(t.x, 0.0, t.y, 0.5):
                    continue
                if "Geyser" in t.kind and not _on_grid(t.x, 0.5, t.y, 0.5):
                    continue
                key = (t.kind, round(t.x * 100), round(t.y * 100))
                if key in seen:
                    continue
                seen.add(key)
            unique.append(t)
        return unique

    def where_now(self, tag):
        """(x, y) of the drawn thing `tag` this moment, or None when it is gone
        (or, for the enemy, back in the fog)."""
        obj = self.read(tag, OBJ_SIZE)
        if len(obj) < OBJ_SIZE or struct.unpack_from("<Q", obj, 0)[0] != self.lo + ACTOR_TYPE:
            return None
        if obj[0x4c:0x50] != ONE or not self._alive(obj, tag):
            return None
        if SIDES.get(obj[0x40 + 0x350] >> 4) == ENEMY and obj[0xa9] == 0:
            return None
        x, y = struct.unpack_from("<ff", obj, 0x40)
        return (x, y) if 0 < x < 1024 and 0 < y < 1024 else None

    def kind_of(self, model):
        kind = self.models.get(model)
        if kind is None and model:
            for start, k in MODEL_FAMILIES:
                if model.startswith(start):
                    kind = k
                    break
            self.models[model] = kind
        return kind

    @staticmethod
    def _alive(obj, addr):
        """A drawn thing in use points to itself at +0x88 (a freed one's leftovers may not)."""
        return struct.unpack_from("<Q", obj, 0x88)[0] == addr


def find_game():
    """The pid of the running StarCraft II (SC2_x64.exe), or None."""
    import subprocess
    out = subprocess.run(["tasklist", "/fi", "imagename eq SC2_x64.exe", "/fo", "csv", "/nh"],
                         capture_output=True, text=True, creationflags=0x08000000).stdout
    for line in out.splitlines():
        if line.startswith('"SC2_x64'):
            return int(line.split('","')[1])
    return None
