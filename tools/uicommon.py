"""Paths to the top bar's labels that hold in two different games. OFFLINE.

Game A: 10000 Feet, game B: Lava Flow; in each the supply text "12/15" is
found, its holder, and the minerals holder 4 labels (4 * 0xc0) before it;
then every pointer chain (up to LEVELS steps, reach REACH) from the game
program to the minerals holder. Chains found in both games are printed and
saved to uipath_good.txt.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uitext import find_text, pointers_to  # noqa: E402
from uipath import gstr  # noqa: E402

LEVELS = int(os.environ.get("LEVELS", "4"))
REACH = int(os.environ.get("REACH", "0x400"), 0)


def all_chains(blobs, target, lo, hi):
    chains, frontier, found = {target: []}, {target}, set()
    for level in range(1, LEVELS + 1):
        ptrs = ps.pointers_to(blobs, frontier, REACH)
        frontier = set()
        for addr, (t, off) in ptrs.items():
            if addr in chains:
                continue
            chains[addr] = [off] + chains[t]
            if lo <= addr < hi:
                found.add(tuple([addr - lo] + chains[addr]))
            else:
                frontier.add(addr)
        print(f"   level {level}: {len(ptrs)} pointers, {len(found)} from the game program")
        if len(frontier) > 150000:
            break
    return found


def one_game(mapname):
    game = ps.start_game(mapname=mapname)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objs = find_text(blobs, "12/15")
        holders = [a for a, t, off in pointers_to(blobs, [o - 8 for o in objs], 0)
                   if not lo <= a < hi and a < 0x7FF000000000]
        print(f" {mapname}: '12/15' objects {len(objs)}, holders {[hex(a) for a in holders]}")
        for holder in holders:
            first = holder - 4 * 0xc0
            texts = [gstr(h, struct.unpack('<Q', mp.read(h, first + k * 0xc0, 8))[0]) for k in range(5)]
            print("  labels:", texts)
            if texts[0] is not None:
                return all_chains(blobs, first, lo, hi)
        return set()
    finally:
        game.close()


def main():
    a = one_game("10000 Feet")
    b = one_game("Lava Flow")
    both = sorted(a & b, key=len)
    print(f"\n{len(both)} chains in both games")
    for c in both[:20]:
        print("  SC2_x64.exe+" + hex(c[0]) + "".join(f" -> +{hex(o)}" for o in c[1:]))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "uipath_good.txt"), "w") as f:
        for c in both:
            f.write(" ".join(hex(x) for x in c) + "\n")


if __name__ == "__main__":
    main()
