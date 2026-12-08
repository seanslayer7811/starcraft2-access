"""The owner of a drawn unit: a 4-byte field (or one pointer away) that has
one value per owner, whatever the unit's type. OFFLINE game, fog off, Terran
mirror (ENEMY=Terran), only real units (SCV, Command Center, minerals, gas).
"""
import os
import struct
import sys
from collections import Counter, defaultdict

os.environ.setdefault("ENEMY", "Terran")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from actorfields import find_objects  # noqa: E402
from actorowner import model_name  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

AROUND = 0x400
REAL = ("scv.m3", "commandcenterex1.m3", "vespenegeyser_ex2.m3")
SHARE = float(os.environ.get("SHARE", "0.9"))


def real(m):
    return m in REAL or m.startswith("crystals_")


def main():
    game = ps.start_game(no_fog=True)
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objects = find_objects(blobs, units)
        entries = []
        for addr, u in objects.items():
            e = addr + 0x40
            m = model_name(h, e)
            if m and real(m):
                entries.append((e, u, m))
        total = Counter(u.owner for _, u, _ in entries)
        print("entries per owner:", dict(total), Counter(m.split("_")[0] for _, _, m in entries))
        values = defaultdict(lambda: defaultdict(Counter))
        for e, u, m in entries:
            around = mp.read(h, e - AROUND, 2 * AROUND)
            for f in range(0, len(around) - 3, 4):
                values[f"E{f - AROUND:+#x}"][u.owner][around[f:f + 4]] += 1
            for o in range(0, len(around) - 7, 8):
                p = struct.unpack_from("<Q", around, o)[0]
                if 0x10000 < p < 0x7FFFFFFFFFFF:
                    b = mp.read(h, p, 0x200)
                    for f in range(0, len(b) - 3, 4):
                        values[f"*(E{o - AROUND:+#x}){f:+#x}"][u.owner][b[f:f + 4]] += 1
        found = []
        for field, per in values.items():
            if set(per) != set(total):
                continue
            mapping = {}
            for owner, c in per.items():
                v, n = c.most_common(1)[0]
                if n < total[owner] * SHARE:
                    break
                mapping[owner] = v
            else:
                if len(set(mapping.values())) == len(mapping):
                    found.append((field, mapping))
        print(f"\nfields with one value per owner, all unit types ({len(found)}):")
        for field, mapping in found[:40]:
            shown = {o: (v.hex(), round(struct.unpack('<f', v)[0], 3)) for o, v in sorted(mapping.items())}
            print(f"  {field}: {shown}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
