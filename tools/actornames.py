"""Where does a unit's model object (actor) lead to the unit's name?
OFFLINE bot-API game.

For every actor, the pointers in it (and one more level) are followed and
the text there compared with the unit's name from the API's game data
("SCV", "CommandCenter", "MineralField"...). Paths that give the right name
for many units are printed, and the owner field is checked on your units.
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
from s2clientprotocol import raw_pb2  # noqa: E402

SPAN = 0x400


def cstr(b):
    end = b.find(b"\0")
    s = b[:end if end >= 0 else len(b)]
    try:
        return s.decode("ascii")
    except UnicodeDecodeError:
        return None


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
        print(f"{len(objects)} actors; kinds: {Counter(names.get(u.unit_type) for u in objects.values())}")
        score, hit_units = Counter(), defaultdict(set)
        owner_check = Counter()
        for addr, u in objects.items():
            want = names.get(u.unit_type, "")
            actor = mp.read(h, addr, SPAN)
            if len(actor) < SPAN:
                continue
            if u.alliance == raw_pb2.Self:
                owner_check[struct.unpack_from("<I", actor, 0x390)[0]] += 1
            for o1 in range(0, SPAN, 8):
                p1 = struct.unpack_from("<Q", actor, o1)[0]
                if not 0x10000 < p1 < 0x7FFFFFFFFFFF:
                    continue
                b1 = mp.read(h, p1, 0x200)
                if cstr(b1[:64]) == want:
                    score[f"*(actor+{hex(o1)})"] += 1
                    hit_units[f"*(actor+{hex(o1)})"].add(u.tag)
                for o2 in range(0, len(b1) - 7, 8):
                    p2 = struct.unpack_from("<Q", b1, o2)[0]
                    if 0x10000 < p2 < 0x7FFFFFFFFFFF:
                        s = cstr(mp.read(h, p2, 64))
                        if s and want and (s == want or s.startswith(want)):
                            key = f"*(*(actor+{hex(o1)})+{hex(o2)})" + ("" if s == want else f" '{s}'")
                            score[key] += 1
                            hit_units[key].add(u.tag)
        print("\nowner field +0x390 on your units:", dict(owner_check))
        print("\npaths to the unit's name:")
        for key, n in sorted(score.items(), key=lambda kv: -len(hit_units[kv[0]]))[:15]:
            print(f"  {key}: {n} actors, {len(hit_units[key])} units")
    finally:
        game.close()


if __name__ == "__main__":
    main()
