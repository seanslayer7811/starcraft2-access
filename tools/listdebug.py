"""Which list holds the units' drawn objects? OFFLINE (fog as given)."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from actorfields import find_objects  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402


def main():
    fogless = len(sys.argv) > 1 and sys.argv[1] == "nofog"
    game = ps.start_game(mapname="Ashen Cradle", no_fog=fogless)
    try:
        m = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = [u for u in obs.observation.raw_data.units if u.owner != 16]
        blobs = [(b, mp.read(m.h, b, s), k) for b, s, k in mp.regions(m.h)]
        blobs = [b for b in blobs if b[1]]
        objs = find_objects(blobs, units)
        print(f"{len(objs)} drawn objects for {len(units)} player units")
        head = memreader.LIST_HEAD
        for base, data, kind in blobs:
            i = data.find(head)
            while i != -1:
                start = base + i + 32
                b = m.read(start, 8 * 20000)
                vals = struct.unpack(f"<{len(b) // 8}Q", b)
                n = next((k for k, v in enumerate(vals) if not memreader._ok(v)), len(vals))
                inside = sum(1 for v in vals[:n] if v in objs)
                plus40 = sum(1 for v in vals[:n] if v - 0x40 in objs or v + 0x40 in objs)
                print(f"  list {hex(start)} (region type {hex(kind)}): {n} entries, {inside} unit objects, "
                      f"{plus40} off by 0x40")
                i = data.find(head, i + 8)
        from collections import Counter
        from actorowner import model_name
        types = Counter()
        rows = []
        for a, u in sorted(objs.items()):
            vt = m.q(a)
            mn = model_name(m.h, a + 0x40)
            types[(hex(vt - m.lo) if m.lo <= vt < m.hi else "heap", bool(mn))] += 1
            region = next((b for b, d, k in blobs if b <= a < b + len(d)), 0)
            rows.append((hex(a), hex(region), hex(a - region), u.unit_type, mn,
                         hex(vt - m.lo) if m.lo <= vt < m.hi else hex(vt)))
        print("types at the object start (with a model?):", types)
        for r in rows[:40]:
            print("   ", r)
        # With a model: their type pointer; how many objects of that type are in memory?
        with_model = Counter(r[5] for r in rows if r[4])
        print("types of the ones with a model:", with_model)
        import numpy as np
        for t, _ in with_model.most_common(3):
            vt = m.lo + int(t, 16)
            n, regions = 0, Counter()
            for base, data, _ in blobs:
                a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
                hits = np.nonzero(a == vt)[0]
                n += len(hits)
                if len(hits):
                    regions[hex(base)] += len(hits)
            print(f"  type {t}: {n} objects in memory, regions {regions.most_common(8)}")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
