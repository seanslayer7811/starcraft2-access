"""Paths from a unit's drawn position to text naming the unit, searched on
both sides of the position (the object may start before it). OFFLINE game.

For each model entry E (x, y, height, 1.0), every pointer in E-0x400..E+0x400
is followed two levels; the text found (ASCII or UTF-16) is searched for the
unit's name, case ignored. A path that names SCV, CommandCenter, minerals and
geysers alike is the unit's type.
"""
import os
import re
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from actorfields import find_objects  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

AROUND = 0x400
ENTRY = 0x40


def ptrs(blob):
    for o in range(0, len(blob) - 7, 8):
        p = struct.unpack_from("<Q", blob, o)[0]
        if 0x10000 < p < 0x7FFFFFFFFFFF:
            yield o, p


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
        # One entry per kind is enough per run of the path test; take up to 6 per kind.
        per_kind = defaultdict(list)
        for addr, u in objects.items():
            if len(per_kind[u.unit_type]) < 6:
                per_kind[u.unit_type].append((addr + ENTRY, u))
        kinds_ok = defaultdict(set)
        examples = {}
        for kind, entries in per_kind.items():
            name = names.get(kind, "")
            pat = re.compile(re.escape(name).encode(), re.I)
            pat16 = re.compile(re.escape(name.encode("utf-16-le")), re.I)
            for e, u in entries:
                around = mp.read(h, e - AROUND, 2 * AROUND)
                for o1, p1 in ptrs(around):
                    b1 = mp.read(h, p1, 0x100)
                    for m in (pat.search(b1), pat16.search(b1)):
                        if m:
                            key = f"E{o1 - AROUND:+#x} @{m.start():#x}"
                            kinds_ok[key].add(name)
                            examples[key] = b1[max(0, m.start() - 8):m.start() + 40]
                    for o2, p2 in ptrs(b1):
                        b2 = mp.read(h, p2, 0x80)
                        for m in (pat.search(b2), pat16.search(b2)):
                            if m:
                                key = f"E{o1 - AROUND:+#x} -> +{o2:#x} @{m.start():#x}"
                                kinds_ok[key].add(name)
                                examples[key] = b2[max(0, m.start() - 8):m.start() + 40]
        print("kinds present:", sorted(names.get(k, k) for k in per_kind))
        print("\npaths naming the most kinds:")
        for key, ks in sorted(kinds_ok.items(), key=lambda kv: -len(kv[1]))[:20]:
            print(f"  {key}: {len(ks)} kinds {sorted(ks)}  e.g. {examples[key]!r}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
