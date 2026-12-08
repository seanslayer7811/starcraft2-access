"""Test fixed paths in a FRESH offline game (optionally another map).

    checkpaths.py actor [map]   paths in actorpaths.txt -> the drawn-things array
    checkpaths.py ui [map]      the resource and selection label paths

A path "off o1 o2 ... on" means: p = exe+off; then p = *p + o1, ... ; the
last value is the address of the thing. (Each step: read a pointer, add.)
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
UI_PATHS = {
    "minerals label": [0x58812d0, 0x3e0, 0x28],
    "selection health": [0x3a1cb78, 0x230, 0x328],
}


def q(h, a):
    b = mp.read(h, a, 8)
    return struct.unpack("<Q", b)[0] if len(b) == 8 else 0


def follow(h, lo, path):
    p = lo + path[0]
    for o in path[1:]:
        v = q(h, p)
        if not 0x10000 < v < 0x7FFFFFFFFFFF:
            return None
        p = v + o
    return p


def actors_ok(h, start, n=400):
    """How many of the first n entries point to a drawn object (x, y, z, 1.0 at +0x40)."""
    ok = 0
    blob = mp.read(h, start, n * 8)
    for k in range(len(blob) // 8):
        v = struct.unpack_from("<Q", blob, k * 8)[0]
        if 0x10000 < v < 0x7FFFFFFFFFFF and mp.read(h, v + 0x4c, 4) == struct.pack("<f", 1.0):
            ok += 1
    return ok


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "actor"
    mapname = sys.argv[2] if len(sys.argv) > 2 else "10000 Feet"
    game = ps.start_game(mapname=mapname)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, _ = ps.module_range(game.process.pid)
        if what == "actor":
            with open(os.path.join(HERE, "actorpaths.txt")) as f:
                paths = [[int(x, 16) for x in line.split()] for line in f if line.strip()]
            for path in paths:
                a = follow(h, lo, path)
                print(f"  {' '.join(hex(x) for x in path)}: "
                      f"{hex(a) if a else None} -> {actors_ok(h, a) if a else 0} of 400 drawn objects")
        elif what == "uifile":
            # every path in uipath.txt: which still lead to the top bar's labels?
            with open(os.path.join(HERE, "uipath.txt")) as f:
                paths = [[int(x, 16) for x in line.split()] for line in f if line.strip()]
            good = []
            for path in paths:
                a = follow(h, lo, path)
                texts = [gstr(h, q(h, a + k * 0xc0)) for k in range(5)] if a else []
                if texts and texts[0] is not None and texts[4] and "/" in texts[4]:
                    good.append(path)
                    print("  good:", " ".join(hex(x) for x in path), texts)
            print(f"{len(good)} of {len(paths)} paths still lead to the top bar")
            with open(os.path.join(HERE, "uipath_good.txt"), "w") as f:
                for path in good:
                    f.write(" ".join(hex(x) for x in path) + "\n")
        else:
            for name, path in UI_PATHS.items():
                a = follow(h, lo, path)
                v = q(h, a) if a else 0
                print(f"  {name}: {gstr(h, v) if v else None!r}")
                if name == "minerals label" and a:
                    print("   top bar:", [gstr(h, q(h, a + k * 0xc0)) for k in range(5)])
    finally:
        game.close()


if __name__ == "__main__":
    main()
