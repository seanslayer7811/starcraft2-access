"""Which field near a drawn unit's position holds its owner? OFFLINE game
with the fog off, so the enemy's units are drawn too.

For every model entry E of a unit with a model name (see actormodel.py),
1-byte and 4-byte fields in E-0x400..E+0x400, and one pointer level, are
compared with the owner (1 you, 2 the A.I., 16 neutral). Fields right for
every unit of all three owners are printed.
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
AROUND = 0x400


def model_name(h, e):
    p = struct.unpack("<Q", mp.read(h, e + 0x118, 8) or b"\0" * 8)[0]
    if not 0x10000 < p < 0x7FFFFFFFFFFF:
        return None
    p2 = struct.unpack("<Q", mp.read(h, p + 0xf0, 8) or b"\0" * 8)[0]
    if not 0x10000 < p2 < 0x7FFFFFFFFFFF:
        return None
    b = mp.read(h, p2, 64)
    end = b.find(b"\0")
    try:
        s = b[:end].decode("ascii")
    except UnicodeDecodeError:
        return None
    return s if s.endswith(".m3") else None


def main():
    game = ps.start_game(no_fog=True)
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        print("owners in the game:", Counter(u.owner for u in units))
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objects = find_objects(blobs, units)
        entries = []
        for addr, u in objects.items():
            e = addr + ENTRY
            m = model_name(h, e)
            if m and not m.startswith("aibeacon"):
                entries.append((e, u, m))
        if os.environ.get("PLAYERS_ONLY"):
            entries = [x for x in entries if x[1].owner != 16]
        print(f"{len(entries)} drawn units; owners {Counter(u.owner for _, u, _ in entries)}; "
              f"models {Counter(m for _, _, m in entries)}")
        good = defaultdict(Counter)   # field -> Counter(owner it was right for)
        total = Counter(u.owner for _, u, _ in entries)
        values = defaultdict(lambda: defaultdict(Counter))   # field -> owner -> Counter(value)
        for e, u, m in entries:
            around = mp.read(h, e - AROUND, 2 * AROUND)
            for f in range(0, len(around)):
                values[f"E{f - AROUND:+#x} u8"][u.owner][around[f]] += 1
            for o in range(0, len(around) - 7, 8):
                p = struct.unpack_from("<Q", around, o)[0]
                if 0x10000 < p < 0x7FFFFFFFFFFF:
                    b = mp.read(h, p, 0x200)
                    for f in range(len(b)):
                        values[f"*(E{o - AROUND:+#x}){f:+#x} u8"][u.owner][b[f]] += 1
        maps = []
        for field, per in values.items():
            if set(per) != set(total):
                continue
            mapping, ok = {}, True
            for owner, c in per.items():
                v, n = c.most_common(1)[0]
                if n < total[owner] * float(os.environ.get("SHARE", "0.95")):
                    ok = False
                    break
                mapping[owner] = v
            if ok and len(set(mapping.values())) == len(mapping):
                maps.append((field, mapping))
        print(f"\nfields with one value per owner ({len(maps)}):")
        for field, mapping in maps[:30]:
            print(f"  {field}: {mapping}")
        for e, u, m in entries[:0]:
            around = mp.read(h, e - AROUND, 2 * AROUND)
            places = [("E", around, -AROUND)]
            for o in range(0, len(around) - 7, 8):
                p = struct.unpack_from("<Q", around, o)[0]
                if 0x10000 < p < 0x7FFFFFFFFFFF:
                    b = mp.read(h, p, 0x200)
                    if b:
                        places.append((f"*(E{o - AROUND:+#x})", b, 0))
            for name, blob, shift in places:
                for f in range(0, len(blob)):
                    if blob[f] == u.owner:
                        good[f"{name}{f + shift:+#x} u8"][u.owner] += 1
        need = set(total)
        best = [(k, c) for k, c in good.items()
                if set(c) >= need and all(c[o] >= total[o] * 0.95 for o in need)]
        print(f"\nfields right for >=95% of every owner ({len(best)}):")
        for k, c in sorted(best)[:30]:
            print(f"  {k}: {dict(c)}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
