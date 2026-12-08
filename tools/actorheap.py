"""How much memory holds the drawn objects (type exe+0x2e89598 at their start)?
OFFLINE. Regions (VirtualQuery) containing them: count and total size, and
how long reading + searching only those takes. Then after a minute of play
(with units made), how many objects are in regions not seen at first.
"""
import ctypes
import os
import sys
import time
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, common_pb2  # noqa: E402

TYPE = 0x2e89598


def regions_with(m, blobs):
    vt = m.lo + TYPE
    found = {}
    for base, data, _ in blobs:
        a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
        n = int(np.count_nonzero(a == vt))
        if n:
            found[base] = (len(data), n)
    return found


def main():
    game = ps.start_game(mapname="Ashen Cradle", no_fog=True)
    try:
        m = memreader.GameMemory(game.process.pid)
        blobs = [(b, mp.read(m.h, b, s), k) for b, s, k in mp.regions(m.h)]
        blobs = [b for b in blobs if b[1]]
        first = regions_with(m, blobs)
        size = sum(s for s, _ in first.values())
        print(f"{sum(n for _, n in first.values())} objects in {len(first)} regions, {size / 1e6:.1f} MB")
        print("  region sizes:", Counter(s for s, _ in first.values()).most_common(8))
        t = time.monotonic()
        vt = m.lo + TYPE
        n = 0
        for base, (s, _) in first.items():
            d = m.read(base, s)
            a = np.frombuffer(d, dtype="<u8", count=len(d) // 8)
            n += int(np.count_nonzero(a == vt))
        print(f"  reading and searching only those: {time.monotonic() - t:.3f} s, {n} objects")
        # Make units for a while.
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=t, owner=1, pos=common_pb2.Point2D(x=cc.pos.x + 6, y=cc.pos.y), quantity=10))
            for t in (48, 51, 33, 54, 49)]))
        game.request(step=sc.RequestStep(count=22 * 60))
        blobs = [(b, mp.read(m.h, b, s), k) for b, s, k in mp.regions(m.h)]
        blobs = [b for b in blobs if b[1]]
        later = regions_with(m, blobs)
        new = {b: v for b, v in later.items() if b not in first}
        print(f"a minute later: {sum(n for _, n in later.values())} objects in {len(later)} regions; "
              f"{sum(n for _, n in new.values())} objects in {len(new)} new regions "
              f"({sum(s for s, _ in new.values()) / 1e6:.1f} MB)")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
