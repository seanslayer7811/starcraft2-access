"""What model file does each drawn unit name? OFFLINE game.

For each model entry E: the text at *(E+0x118)+0xf0 (the model's file name,
found by actornames2.py), printed per unit kind with how often it shows.
"""
import os
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from actorfields import find_objects  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

ENTRY = 0x40
O1 = int(os.environ.get("O1", "0x118"), 0)
O2 = int(os.environ.get("O2", "0xf0"), 0)


def text(h, addr, n=64):
    b = mp.read(h, addr, n)
    end = b.find(b"\0")
    try:
        return b[:end if end >= 0 else n].decode("ascii")
    except UnicodeDecodeError:
        return "?"


def main():
    game = ps.start_game()
    try:
        data, _ = game.request(data=sc.RequestData(unit_type_id=True))
        names = {t.unit_id: t.name for t in data.units}
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objects = find_objects(blobs, units)
        seen = defaultdict(Counter)
        per_unit = defaultdict(set)
        for addr, u in objects.items():
            e = addr + ENTRY
            p = struct.unpack("<Q", mp.read(h, e + O1, 8) or b"\0" * 8)[0]
            t = "-"
            if 0x10000 < p < 0x7FFFFFFFFFFF:
                p2 = struct.unpack("<Q", mp.read(h, p + O2, 8) or b"\0" * 8)[0]
                t = text(h, p2) if 0x10000 < p2 < 0x7FFFFFFFFFFF else "-"
            seen[names.get(u.unit_type)][t] += 1
            if t.endswith(".m3"):
                per_unit[names.get(u.unit_type)].add(u.tag)
        for kind, c in sorted(seen.items()):
            total = sum(1 for u in units if names.get(u.unit_type) == kind)
            print(f"{kind} ({total} units, {len(per_unit[kind])} named by a model): {c.most_common(4)}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
