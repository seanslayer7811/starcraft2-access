"""Find a fixed path from the game program to the minimap's dot list.

Starts an OFFLINE bot-API game (same SC2_x64.exe as the official game; no
Battle.net), finds the minimap dot of one of your workers (colour, x, y),
walks back to the start of the list, then searches memory for pointers to
it, level by level, until a pointer lies inside SC2_x64.exe itself (a fixed
place). Prints the chains as  SC2_x64.exe+offset -> +o1 -> +o2 ...

    ptrscan.py [levels] [reach]
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import memprobe as mp  # noqa: E402
import sc2api  # noqa: E402
import maplist  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402

GREEN = 0xFF00FF00
STRIDE = 0x14            # colour, x, y, w, h


def module_range(pid, name="SC2_x64.exe"):
    psapi = ctypes.WinDLL("psapi")
    handle = mp.kernel32.OpenProcess(0x410, False, pid)
    mods = (ctypes.c_void_p * 1024)()
    need = wt.DWORD()
    psapi.EnumProcessModulesEx(handle, mods, ctypes.sizeof(mods), ctypes.byref(need), 3)
    for m in mods[:need.value // 8]:
        buf = ctypes.create_unicode_buffer(260)
        psapi.GetModuleBaseNameW(handle, ctypes.c_void_p(m), buf, 260)
        if buf.value.lower() == name.lower():
            class MI(ctypes.Structure):
                _fields_ = [("base", ctypes.c_void_p), ("size", wt.DWORD), ("entry", ctypes.c_void_p)]
            mi = MI()
            psapi.GetModuleInformation(handle, ctypes.c_void_p(m), ctypes.byref(mi), ctypes.sizeof(mi))
            return mi.base, mi.base + mi.size
    return None


def start_game(no_fog=False, steps=40, mapname="10000 Feet"):
    maps = maplist.melee_maps()
    name, path = next((n, p) for n, p in maps if n.startswith(mapname))
    game = sc2api.Game(fullscreen=False)
    game.connect()
    game.request(create_game=sc.RequestCreateGame(
        local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
        player_setup=[sc.PlayerSetup(type=sc.Participant, race=getattr(common, os.environ.get("RACE", "Terran")))] + [
            sc.PlayerSetup(type=sc.Computer, race=getattr(common, os.environ.get("ENEMY", "Zerg")),
                           difficulty=sc.VeryEasy) for _ in range(int(os.environ.get("AIS", "1")))],
        realtime=bool(os.environ.get("REALTIME")), disable_fog=no_fog))
    camera = sc.SpatialCameraSetup(width=24)
    camera.resolution.x = camera.resolution.y = 64
    camera.minimap_resolution.x = camera.minimap_resolution.y = 64
    game.request(join_game=sc.RequestJoinGame(race=getattr(common, os.environ.get("RACE", "Terran")), options=sc.InterfaceOptions(
        raw=True, score=True, feature_layer=camera)))
    if os.environ.get("REALTIME"):
        import time
        time.sleep(steps / 22.4)
    else:
        game.request(step=sc.RequestStep(count=steps))
    return game


def find_list(blobs, units):
    """(address of the first dot, number of dots) of the list holding a worker's dot."""
    workers = [u for u in units if u.alliance == raw_pb2.Self and u.unit_type == 45]
    for u in workers:
        pat = struct.pack("<Iff", GREEN, u.pos.x, u.pos.y)
        for base, data, _ in blobs:
            i = data.find(pat)
            while i != -1:
                start = i
                while start - STRIDE >= 0 and data[start - STRIDE + 3] == 0xFF:   # alpha of the colour
                    x, y = struct.unpack_from("<ff", data, start - STRIDE + 4)
                    if not (0 <= x < 300 and 0 <= y < 300):
                        break
                    start -= STRIDE
                end = i
                while end + STRIDE + 12 <= len(data) and data[end + STRIDE + 3] == 0xFF:
                    end += STRIDE
                return base + start, (end - start) // STRIDE + 1
                i = data.find(pat, i + 1)
    return None, 0


def find_actor(blobs, units):
    """Address of a worker's model entry: x, y, height, then 1.0 (as seen in memprobe)."""
    one = struct.pack("<f", 1.0)
    for u in [u for u in units if u.alliance == raw_pb2.Self and u.unit_type == 45]:
        pat = struct.pack("<ff", u.pos.x, u.pos.y)
        for base, data, _ in blobs:
            i = data.find(pat)
            while i != -1:
                if data[i + 12:i + 16] == one:
                    return base + i
                i = data.find(pat, i + 1)
    return None


def pointers_to(blobs, targets, reach):
    if not targets:
        return {}
    """{address of a qword: (target, offset)} for qwords pointing at most
    `reach` bytes before a target (target - value = offset)."""
    t = np.array(sorted(targets), dtype=np.uint64)
    out = {}
    for base, data, _ in blobs:
        n = len(data) // 8
        if not n:
            continue
        arr = np.frombuffer(data, dtype="<u8", count=n)
        idx = np.searchsorted(t, arr, side="left")          # first target >= value
        ok = idx < len(t)
        idx2 = np.where(ok, idx, 0)
        diff = t[idx2] - arr
        hit = ok & (diff <= reach) & (arr > 0x10000)
        for k in np.nonzero(hit)[0][:200000]:
            out[base + int(k) * 8] = (int(t[idx2[k]]), int(diff[k]))
    return out


def main():
    levels = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    reach = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x400
    game = start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        pid = game.process.pid
        lo, hi = module_range(pid)
        print(f"SC2_x64.exe at {hex(lo)}..{hex(hi)}")
        handle = mp.kernel32.OpenProcess(0x410, False, pid)
        t0 = time.time()
        blobs = [(b, mp.read(handle, b, s), k) for b, s, k in mp.regions(handle)]
        blobs = [b for b in blobs if b[1]]
        print(f"read {sum(len(b[1]) for b in blobs) / 1e6:.0f} MB, {time.time() - t0:.1f} s")
        if "actor" in sys.argv:
            first = find_actor(blobs, units)
            if not first:
                print("no model entry of a worker found")
                return
            print(f"worker model entry at {hex(first)}")
        else:
            first, count = find_list(blobs, units)
            if not first:
                print("no minimap dot of a worker found")
                return
            print(f"dot list at {hex(first)}, {count} dots")
        chains = {first: []}            # address -> [(offset), ...] back to the list
        frontier = {first}
        found = []
        for level in range(1, levels + 1):
            t0 = time.time()
            ptrs = pointers_to(blobs, frontier, reach)
            print(f"level {level}: {len(ptrs)} pointers ({time.time() - t0:.1f} s)")
            frontier = set()
            for addr, (target, off) in ptrs.items():
                if addr in chains:
                    continue
                chains[addr] = [off] + chains[target]
                if lo <= addr < hi:
                    found.append((addr - lo, chains[addr]))
                else:
                    frontier.add(addr)
            if found:
                break
            if len(frontier) > 300000:
                print("too many to follow")
                break
        for off, chain in sorted(found)[:40]:
            print("  SC2_x64.exe+" + hex(off) + "".join(f" -> +{hex(o)}" for o in chain))
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ptrscan.txt"), "w") as f:
            for off, chain in sorted(found):
                f.write(hex(off) + " " + " ".join(hex(o) for o in chain) + "\n")
        print(len(found), "chains; saved to tools\\ptrscan.txt")
    finally:
        game.close()


if __name__ == "__main__":
    main()
