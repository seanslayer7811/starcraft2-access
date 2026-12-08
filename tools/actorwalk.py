"""Walk the linked lists between drawn objects (nodes at +0xb8 and +0xf8:
owner, next, previous). OFFLINE, fog off. From an SCV's object: where does
each list go, what models are on it, and what is at its end (the head)?
"""
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from actorfields import find_objects  # noqa: E402
from actorowner import model_name  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

TYPE = 0x2e89598


def walk(m, start, node, step):
    """Follow node+step from object `start`; returns [(object, model)] and the stop reason."""
    seen, out = set(), []
    p = start + node
    for _ in range(20000):
        nxt = m.q(p + step)
        if not memreader._ok(nxt):
            return out, f"bad pointer {hex(nxt)}"
        if nxt in seen:
            return out, "back to the start" if nxt == start + node else "loop"
        seen.add(nxt)
        obj = nxt - node
        if m.q(obj) != m.lo + TYPE:
            owner = m.q(nxt)
            return out, (f"head at {hex(nxt)} (not a drawn object; its first qword {hex(owner)}, "
                         f"type there {hex(m.q(owner) - m.lo) if memreader._ok(owner) else '-'})")
        out.append((obj, model_name(m.h, obj + 0x40)))
        p = nxt
    return out, "too long"


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"), no_fog=True)
    try:
        m = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = [u for u in obs.observation.raw_data.units if u.unit_type == 45]
        blobs = [(b, mp.read(m.h, b, s), k) for b, s, k in mp.regions(m.h)]
        blobs = [b for b in blobs if b[1]]
        objs = [a for a, u in find_objects(blobs, units).items()
                if m.q(a) == m.lo + TYPE and model_name(m.h, a + 0x40) == "scv.m3"]
        start = objs[0]
        print("SCV object", hex(start), "player units", sum(1 for u in obs.observation.raw_data.units
                                                            if u.owner != 16), "all", len(obs.observation.raw_data.units))
        for node in (0xb8, 0xf8):
            for step, name in ((8, "next"), (16, "previous")):
                out, why = walk(m, start, node, step)
                models = Counter(mn for _, mn in out)
                print(f" node +{hex(node)} {name}: {len(out)} objects, stop: {why}")
                print("    ", models.most_common(25))
        # Every object of the heads' type: walk its +0xb8 list.
        import numpy as np
        vt = m.lo + 0x2e8ef20
        heads = []
        for base, data, _ in blobs:
            a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            heads += [base + int(k) * 8 for k in np.nonzero(a == vt)[0]]
        print(f"{len(heads)} objects of type 0x2e8ef20")
        total = Counter()
        per = []
        for hd in heads:
            out, why = walk(m, hd, 0xb8, 8)
            total.update(mn for _, mn in out)
            per.append(len(out))
        print("  list sizes:", Counter(per).most_common(10))
        units = {"scv.m3", "drone.m3", "commandcenterex1.m3", "hatcheryex1mp.m3", "overlord.m3"}
        print("  unit models on them:", {k: v for k, v in total.items() if k in units},
              "crystals", sum(v for k, v in total.items() if k and k.startswith("crystals")))
        # Where are the heads kept? pointers to them, runs.
        hs = np.array(sorted(heads), dtype=np.uint64)
        cells = []
        for base, data, _ in blobs:
            a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            cells += [(base + int(k) * 8) for k in np.nonzero(np.isin(a, hs))[0]]
        cells.sort()
        groups, cur = [], []
        for c in cells:
            if cur and c - cur[-1] > 0x40:
                groups.append(cur)
                cur = []
            cur.append(c)
        if cur:
            groups.append(cur)
        groups.sort(key=len, reverse=True)
        for g in groups[:6]:
            print(f"  run of pointers to them at {hex(g[0])}: {len(g)}; before "
                  f"{[hex(x) for x in struct.unpack('<4Q', m.read(g[0] - 32, 32))]}")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
