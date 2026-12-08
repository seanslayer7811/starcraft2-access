"""The owner field on drawn things vs the API's owner, per kind. OFFLINE,
fog off, Protoss/Zerg/Terran enemies (ENEMY env). For player things: the
bytes at E+0x340..0x360 and which offsets equal (owner+1)*16 for all."""
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"), no_fog=True)
    try:
        m = memreader.GameMemory(game.process.pid)
        m.search(again=True)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = [u for u in obs.observation.raw_data.units if u.owner in (1, 2, 3, 4)]
        things = m.things(every=True)
        rows = Counter()
        fields = defaultdict(Counter)
        n = 0
        for u in units:
            for t in things:
                if abs(t.x - u.pos.x) < 0.01 and abs(t.y - u.pos.y) < 0.01 and t.kind:
                    obj = m.read(t.tag + 0x40, 0x400)
                    rows[(u.owner, t.kind, hex(obj[0x350]))] += 1
                    n += 1
                    for off in range(0, 0x3f8):
                        fields[off][obj[off] == (u.owner + 1) * 16] += 1
                        fields[("x", off)][obj[off] == u.owner] += 1
        for r, c in sorted(rows.items()):
            print("  ", r, c)
        good = [off for off, c in fields.items() if c[True] == n]
        print(f"{n} matched; byte offsets right for all: {[hex(o) if isinstance(o, int) else (o[0], hex(o[1])) for o in good]}")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
