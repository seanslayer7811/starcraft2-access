"""The game's own unit records (the simulation, not the drawing): where are
they, and which fields hold type, owner, health? OFFLINE bot-API game.

Positions in the simulation are fixed point (x * 4096). For each unit the
x is searched, the y looked for nearby, and the distance between them that
repeats for every unit gives the record. Then fields around it are compared
with the API's values.
"""
import os
import struct
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402


def fx(v):
    return round(v * 4096)


def main():
    game = ps.start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = list(obs.observation.raw_data.units)
        mine = [u for u in units if u.alliance == raw_pb2.Self]
        print("tags of yours:", [hex(u.tag) for u in mine[:5]])
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        xs = {fx(u.pos.x): u for u in mine}
        targets = np.array(sorted(xs), dtype=np.int32)
        deltas = Counter()
        where = defaultdict(list)       # delta -> [(x address, unit)]
        for base, data, _ in blobs:
            arr = np.frombuffer(data, dtype="<i4", count=len(data) // 4)
            for k in np.nonzero(np.isin(arr, targets))[0]:
                i = int(k) * 4
                u = xs[int(arr[k])]
                want = struct.pack("<i", fx(u.pos.y))
                for d in range(-64, 68, 4):
                    j = i + d
                    if d and 0 <= j and j + 4 <= len(data) and data[j:j + 4] == want:
                        deltas[d] += 1
                        where[d].append((base + i, u))
        print("y found at x+d:", deltas.most_common(6))
        for d, _ in deltas.most_common(3):
            hits = where[d]
            per_unit = Counter(u.tag for _, u in hits)
            print(f"\nd={d}: {len(hits)} records, units {len(per_unit)} of {len(mine)}")
            addrs = sorted({a for a, _ in hits})
            gaps = Counter(addrs[n + 1] - addrs[n] for n in range(len(addrs) - 1))
            print("  gaps between records:", [(hex(g), n) for g, n in gaps.most_common(5)])
            # Fields around the x that match type / owner / health / tag for every record.
            score = defaultdict(Counter)
            for a, u in hits:
                rec = mp.read(h, a - 0x200, 0x400)
                if len(rec) < 0x400:
                    continue
                checks = {
                    "type u16": struct.pack("<H", u.unit_type),
                    "owner u8": bytes([u.owner]),
                    "health fixed": struct.pack("<i", fx(u.health)),
                    "health float": struct.pack("<f", u.health),
                    "tag low16": struct.pack("<H", u.tag & 0xFFFF),
                    "tag index": struct.pack("<I", u.tag >> 18),
                    "tag32": struct.pack("<I", u.tag & 0xFFFFFFFF),
                }
                for name, pat in checks.items():
                    n = len(pat)
                    for off in range(0, 0x400 - n + 1, 1 if n == 1 else 2):
                        if rec[off:off + n] == pat:
                            score[name][off - 0x200] += 1
            for name, c in score.items():
                top = [(hex(o) if o >= 0 else "-" + hex(-o), n) for o, n in c.most_common(4)]
                print(f"  {name}: {top}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
