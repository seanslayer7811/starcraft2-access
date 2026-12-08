"""Can the game's own unit data be found in its memory?

Starts an OFFLINE bot-API game (no Battle.net, so no Warden), paused, and
takes the exact positions of buildings, workers and mineral fields from the
API. Then searches the same game process's memory for those numbers, stored
the ways the engine might keep them: 32-bit floats, or fixed point with 12
or 8 bits of fraction (x * 4096, x * 256). Reads only.

    memprobe.py [map name]
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import sc2api  # noqa: E402
import maplist  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
PROCESS_VM_READ, PROCESS_QUERY_INFORMATION = 0x10, 0x400
MEM_COMMIT = 0x1000
READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}   # READONLY, READWRITE, WRITECOPY, EXEC_READ...


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD), ("Protect", wt.DWORD),
                ("Type", wt.DWORD)]


kernel32.OpenProcess.restype = wt.HANDLE
kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_size_t)]


def regions(handle):
    addr, mbi = 0, MBI()
    while kernel32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base, size = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == MEM_COMMIT and (mbi.Protect & 0xFF) in READABLE and not mbi.Protect & 0x100:
            yield base, size, mbi.Type
        addr = base + size
        if addr >= 0x7FFFFFFFFFFF:
            break


def read(handle, base, size):
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t()
    if kernel32.ReadProcessMemory(handle, ctypes.c_void_p(base), buf, size, ctypes.byref(got)):
        return buf.raw[:got.value]
    return b""


def find_all(blob, pattern):
    out, i = [], blob.find(pattern)
    while i != -1 and len(out) < 50:
        out.append(i)
        i = blob.find(pattern, i + 1)
    return out


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else "10000 Feet"
    maps = maplist.melee_maps()
    name, path = next(((n, p) for n, p in maps if n.lower().startswith(want.lower())), maps[0])
    game = sc2api.Game(fullscreen=False)
    try:
        game.connect()
        game.request(create_game=sc.RequestCreateGame(
            local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
            player_setup=[sc.PlayerSetup(type=sc.Participant, race=common.Terran),
                          sc.PlayerSetup(type=sc.Computer, race=common.Zerg, difficulty=sc.VeryEasy)],
            realtime=False))
        game.request(join_game=sc.RequestJoinGame(race=common.Terran,
                                                  options=sc.InterfaceOptions(raw=True)))
        game.request(step=sc.RequestStep(count=40))
        obs, _ = game.request(observation=sc.RequestObservation())
        o = obs.observation
        print("map", name, "loop", o.game_loop, "minerals", o.player_common.minerals,
              "supply", o.player_common.food_used, "/", o.player_common.food_cap)
        units = o.raw_data.units
        picks = [u for u in units if u.alliance == raw_pb2.Self][:6]
        picks += [u for u in units if u.alliance == raw_pb2.Neutral][:4]
        handle = kernel32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, game.process.pid)
        t = time.time()
        blobs = []
        total = 0
        for base, size, kind in regions(handle):
            data = read(handle, base, size)
            if data:
                blobs.append((base, data, kind))
                total += len(data)
        print(f"read {total / 1e6:.0f} MB in {len(blobs)} regions, {time.time() - t:.1f} s")
        for u in picks:
            x, y = u.pos.x, u.pos.y
            forms = {
                "float x,y": struct.pack("<ff", x, y),
                "fixed12 x,y": struct.pack("<ii", round(x * 4096), round(y * 4096)),
                "fixed8 x,y": struct.pack("<ii", round(x * 256), round(y * 256)),
                "fixed12 x": struct.pack("<i", round(x * 4096)),
                "float x": struct.pack("<f", x),
            }
            line = []
            for label, pat in forms.items():
                hits = []
                for base, data, kind in blobs:
                    hits += [(base + i, kind) for i in find_all(data, pat)]
                line.append(f"{label}={len(hits)}")
                if hits and "," in label:
                    line.append(f"(first {hex(hits[0][0])} type {hex(hits[0][1])})")
            print(f"type {u.unit_type:4d} own {u.owner} pos {x:.3f},{y:.3f} hp {u.health:.0f}: " + " ".join(line))
        # Around every copy of the first worker's position: what else is there?
        scv = next(u for u in picks if u.unit_type == 45)
        pat = struct.pack("<ff", scv.pos.x, scv.pos.y)
        others = {round(u.pos.x, 3) for u in units if u.alliance == raw_pb2.Self}
        for base, data, kind in blobs:
            for i in find_all(data, pat):
                lo = max(0, i - 64)
                chunk = data[lo:i + 96]
                floats = struct.unpack(f"<{len(chunk) // 4}f", chunk[:len(chunk) // 4 * 4])
                ints = struct.unpack(f"<{len(chunk) // 4}i", chunk[:len(chunk) // 4 * 4])
                print(f"\ncopy at {hex(base + i)} (region {hex(base)} type {hex(kind)}, +{hex(i)}):")
                for n in range(0, len(floats), 4):
                    cells = []
                    for k in range(n, min(n + 4, len(floats))):
                        f, v = floats[k], ints[k]
                        mark = "*" if round(f, 3) in others else " "
                        cells.append(f"{v:12d} {f:12.3f}{mark}" if abs(f) < 1e6 and abs(f) > 1e-3
                                     else f"{v:12d} {'':12} ")
                    print(f"  {lo + n * 4 - i:+5d}: " + " | ".join(cells))
        # Follow the pointers near each copy (two levels) and look for names.
        import re
        names = re.compile(rb"(SCV|CommandCenter|MineralField|Mineral|Unit|Actor|Model)[A-Za-z0-9_]*")
        print("\nnames behind the pointers near each copy:")
        for base, data, kind in blobs:
            for i in find_all(data, pat):
                found = Counter()
                for off in range(max(0, i - 0x200) & ~7, min(len(data) - 8, i + 0x200), 8):
                    p = struct.unpack_from("<Q", data, off)[0]
                    if not 0x10000 < p < 0x7FFFFFFFFFFF:
                        continue
                    for q in [p] + [struct.unpack_from("<Q", read(handle, p, 0x100), k)[0]
                                    for k in range(0, 0x100, 8) if len(read(handle, p, 0x100)) == 0x100][:16]:
                        if 0x10000 < q < 0x7FFFFFFFFFFF:
                            for m in names.finditer(read(handle, q, 0x80)):
                                found[(off - i, m.group().decode())] += 1
                print(f"  {hex(base + i)}:", sorted(found)[:12])
        kernel32.CloseHandle(handle)
    finally:
        game.close()


if __name__ == "__main__":
    main()
