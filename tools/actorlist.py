"""Find the game's list of unit model entries: the memory that points to
many of them at once (an array), in an OFFLINE bot-API game.

Every unit's model entry is found by its x, y (then height, then 1.0); an
entry's object starts 0x40 before it (memwalk.py). Then every qword that
points to one of those objects is found, and runs of such qwords close
together (arrays, tables) are reported with how many units they hold.
Then: a fixed path from SC2_x64.exe to the best one.
"""
import os
import struct
import sys
import time
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402

ENTRY = 0x40


def main():
    game = ps.start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        lo, hi = ps.module_range(game.process.pid)
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        one = struct.pack("<f", 1.0)
        objects = {}                     # object address -> unit
        t0 = time.time()
        by_xy = {struct.pack("<ff", u.pos.x, u.pos.y): u for u in units}
        xs = np.array(sorted({struct.unpack("<I", struct.pack("<f", u.pos.x))[0] for u in units}),
                      dtype=np.uint32)
        for base, data, _ in blobs:
            n = len(data) // 4
            arr = np.frombuffer(data, dtype="<u4", count=n)
            for k in np.nonzero(np.isin(arr, xs))[0]:
                i = int(k) * 4
                u = by_xy.get(data[i:i + 8])
                if u is not None and data[i + 12:i + 16] == one:
                    objects[base + i - ENTRY] = u
        kinds = defaultdict(int)
        for u in objects.values():
            kinds[u.alliance] += 1
        print(f"{len(objects)} model entries for {len(units)} units "
              f"(yours {kinds[raw_pb2.Self]}, neutral {kinds[raw_pb2.Neutral]}, "
              f"enemy {kinds[raw_pb2.Enemy]}) in {time.time() - t0:.0f} s")
        targets = np.array(sorted(objects), dtype=np.uint64)
        cells = []                       # addresses of qwords pointing at an object
        for base, data, _ in blobs:
            n = len(data) // 8
            arr = np.frombuffer(data, dtype="<u8", count=n)
            hit = np.isin(arr, targets)
            cells += [base + int(k) * 8 for k in np.nonzero(hit)[0]]
        cells.sort()
        print(f"{len(cells)} pointers to them")
        # Group pointers closer than 0x40 apart.
        groups, cur = [], [cells[0]] if cells else []
        for c in cells[1:]:
            if c - cur[-1] <= 0x40:
                cur.append(c)
            else:
                groups.append(cur)
                cur = [c]
        if cur:
            groups.append(cur)
        groups.sort(key=len, reverse=True)
        for g in groups[:8]:
            us = {objects[v].tag for v in (struct.unpack("<Q", mp.read(h, c, 8))[0] for c in g)
                  if v in objects}
            gaps = sorted({g[n + 1] - g[n] for n in range(len(g) - 1)})[:4]
            print(f"  {hex(g[0])}: {len(g)} pointers, {len(us)} units, gaps {[hex(x) for x in gaps]}")
        if not groups:
            return
        # The list of every unit: the group covering the most units.
        def cover(g):
            return len({objects[v].tag for v in (struct.unpack("<Q", mp.read(h, c, 8))[0] for c in g)
                        if v in objects})
        best_group = max(groups[:8], key=cover)
        best = best_group[0]
        # Walk back to the array's start: while the qwords are heap pointers
        # like the ones in it (same top bits).
        top = struct.unpack("<Q", mp.read(h, best, 8))[0] >> 32
        start = best
        while True:
            v = struct.unpack("<Q", mp.read(h, start - 8, 8))[0]
            if v >> 32 != top:
                break
            start -= 8
        end = best_group[-1]
        while True:
            v = struct.unpack("<Q", mp.read(h, end + 8, 8))[0]
            if v >> 32 != top:
                break
            end += 8
        print(f"array {hex(start)}..{hex(end)}: {(end - start) // 8 + 1} pointers; "
              f"before it {[hex(x) for x in struct.unpack('<4Q', mp.read(h, start - 32, 32))]}")
        best = start
        print(f"following {hex(best)} ({cover(best_group)} units)")
        # What is just before the array (a header: count, capacity?)
        head = struct.unpack("<8Q", mp.read(h, best - 64, 64))
        print("  64 bytes before it:", [hex(x) for x in head])
        # Fixed path to the start of the best array (or to a pointer to it).
        chains, frontier, found = {best: []}, {best}, []
        for level in range(1, int(os.environ.get('LEVELS', '4')) + 1):
            ptrs = ps.pointers_to(blobs, frontier, int(os.environ.get('REACH', '0x400'), 0))
            frontier = set()
            for addr, (target, off) in ptrs.items():
                if addr in chains:
                    continue
                chains[addr] = [off] + chains[target]
                if lo <= addr < hi:
                    found.append((addr - lo, chains[addr]))
                else:
                    frontier.add(addr)
            print(f"level {level}: {len(ptrs)} pointers, {len(found)} from SC2_x64.exe")
            if found or len(frontier) > 300000:
                break
        for off, chain in sorted(found)[:20]:
            print("  SC2_x64.exe+" + hex(off) + "".join(f" -> +{hex(o)}" for o in chain))
    finally:
        game.close()


if __name__ == "__main__":
    main()

