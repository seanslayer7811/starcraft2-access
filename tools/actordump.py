"""Print chosen fields of drawn units, by owner and model. OFFLINE game,
fog off.  FIELDS=0x1b0,0x1b4,0x2f8 (offsets from the position E, as u32).
"""
import os
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from actorfields import find_objects  # noqa: E402
from actorowner import model_name  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

FIELDS = [int(f, 0) for f in os.environ.get("FIELDS", "0x1b0,0x1b4,0x2f8,0x2a4,0xc4").split(",")]


def main():
    game = ps.start_game(no_fog=True)
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objects = find_objects(blobs, units)
        rows = defaultdict(Counter)
        for addr, u in objects.items():
            e = addr + 0x40
            m = model_name(h, e)
            if not m:
                continue
            vals = tuple(hex(struct.unpack("<I", mp.read(h, e + f, 4))[0]) for f in FIELDS)
            rows[(u.owner, m)][vals] += 1
        print("fields:", [hex(f) for f in FIELDS])
        for (owner, m), c in sorted(rows.items()):
            print(f"owner {owner:2d} {m:28s} {c.most_common(3)}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
