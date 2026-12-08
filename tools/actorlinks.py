"""What points to the units' drawn objects? (A linked list between them, a
table...) OFFLINE, fog off, Ashen Cradle.
For each unit object A (type exe+0x2e89598 at A): every qword in memory
pointing into A..A+0x400, as (where it is, the offset it points to); and
whether the holder is itself inside another drawn object (same type).
"""
import os
import struct
import sys
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from actorfields import find_objects  # noqa: E402
from actorowner import model_name  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

TYPE = 0x2e89598


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"), no_fog=True)
    try:
        m = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = [u for u in obs.observation.raw_data.units if u.owner != 16]
        blobs = [(b, mp.read(m.h, b, s), k) for b, s, k in mp.regions(m.h)]
        blobs = [b for b in blobs if b[1]]
        objs = {a: u for a, u in find_objects(blobs, units).items()
                if m.q(a) == m.lo + TYPE and (model_name(m.h, a + 0x40) or "").replace("aibeacon", "") ==
                (model_name(m.h, a + 0x40) or "") and model_name(m.h, a + 0x40)}
        print(f"{len(objs)} unit objects with a model")
        starts = np.array(sorted(objs), dtype=np.uint64)
        holders = []
        for base, data, _ in blobs:
            a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            idx = np.searchsorted(starts, a, side="right") - 1
            ok = idx >= 0
            idx2 = np.where(ok, idx, 0)
            off = a - starts[idx2]
            hit = np.nonzero(ok & (off < 0x400))[0]
            for k in hit:
                holders.append((base + int(k) * 8, int(starts[idx2[k]]), int(off[k])))
        print(f"{len(holders)} pointers into them")
        # The holder's own object: is it inside another unit object?
        inside = Counter()
        loose = Counter()
        for h, target, off in holders:
            i = np.searchsorted(starts, h, side="right") - 1
            if i >= 0 and h - int(starts[i]) < 0x400:
                inside[(hex(h - int(starts[i])), hex(off))] += 1
            else:
                loose[hex(off)] += 1
        print("held from inside another unit object (holder offset, target offset):", inside.most_common(15))
        print("held from elsewhere, by target offset:", loose.most_common(15))
        other = Counter()
        for h, target, off in holders:
            i = np.searchsorted(starts, h, side="right") - 1
            if i >= 0 and h - int(starts[i]) < 0x400 and int(starts[i]) != target:
                other[(hex(h - int(starts[i])), hex(off))] += 1
        print("held from inside ANOTHER unit object:", other.most_common(15))
        # Runs of pointers from elsewhere (arrays): which cover the most units?
        for want in (0x0, 0x160, 0x378, 0xa0):
            cells = sorted((h, t) for h, t, off in holders if off == want
                           and not (np.searchsorted(starts, h, side="right") - 1 >= 0
                                    and h - int(starts[np.searchsorted(starts, h, side="right") - 1]) < 0x400))
            groups, cur = [], []
            for h, t in cells:
                if cur and h - cur[-1][0] > 0x40:
                    groups.append(cur)
                    cur = []
                cur.append((h, t))
            if cur:
                groups.append(cur)
            groups.sort(key=lambda g: -len({t for _, t in g}))
            for g in groups[:4]:
                before = struct.unpack("<4Q", m.read(g[0][0] - 32, 32))
                print(f"  target +{hex(want)}: run at {hex(g[0][0])}..{hex(g[-1][0])}, {len(g)} pointers, "
                      f"{len({t for _, t in g})} units; 32 bytes before {[hex(x) for x in before]}")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
