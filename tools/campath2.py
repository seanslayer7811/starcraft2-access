"""The camera's object: where it starts (a pointer into the game program, its
type, at the same distance before the camera in both games), then paths to
that start. OFFLINE, two maps. (camprobe.py found the camera itself.)
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import camprobe as cp  # noqa: E402
from uicommon import all_chains  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BACK = 0x4000


def one_game(mapname):
    game = ps.start_game(mapname=mapname)
    try:
        info, _ = game.request(game_info=sc.RequestGameInfo())
        a = info.start_raw.playable_area
        spots = [((a.p0.x * 3 + a.p1.x) / 4, (a.p0.y * 3 + a.p1.y) / 4),
                 ((a.p0.x + a.p1.x * 3) / 4, (a.p0.y + a.p1.y) / 2)]
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        cam = None
        for x, y in spots:
            cx, cy, _ = cp.move(game, x, y)
            blobs = cp.snapshot(h)
            c = cp.float_pairs(blobs, cx, cy)
            cam = c if cam is None else cam & c
        cam = min(a for a in cam if not lo <= a < hi)
        back = mp.read(h, cam - BACK, BACK)
        types = {}
        for d in range(8, BACK + 1, 8):
            v = struct.unpack_from("<Q", back, BACK - d)[0] if d <= len(back) else 0
            if lo <= v < hi:
                types[d] = v - lo
        print(f"  {mapname}: camera at {hex(cam)}, {len(types)} program pointers before it")
        return game, h, lo, hi, cam, types, blobs
    except Exception:
        game.close()
        raise


def main():
    ga = one_game("10000 Feet")
    try:
        gb = one_game("Ashen Cradle")
    except Exception:
        ga[0].close()
        raise
    try:
        same = sorted(d for d, t in ga[5].items() if gb[5].get(d) == t)
        print("same type pointer at these distances before the camera:", [hex(d) for d in same][:20])
        found = []
        for d in same[:6]:
            a = all_chains(ga[6], ga[4] - d, ga[2], ga[3])
            b = all_chains(gb[6], gb[4] - d, gb[2], gb[3])
            both = sorted(a & b, key=len)
            print(f" object at camera-{hex(d)} (type exe+{hex(ga[5][d])}): {len(both)} paths in both")
            for c in both[:6]:
                print("   SC2_x64.exe+" + hex(c[0]) + "".join(f" -> +{hex(o)}" for o in c[1:]) + f"  (+{hex(d)})")
            found += [list(c) + [d] for c in both]
        with open(os.path.join(HERE, "campath_good.txt"), "w") as f:
            for c in found:
                f.write("camera " + " ".join(hex(x) for x in c[:-1]) + f" +{hex(c[-1])}\n")
    finally:
        ga[0].close()
        gb[0].close()


if __name__ == "__main__":
    main()
