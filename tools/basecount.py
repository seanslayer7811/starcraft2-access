"""Bases from the API's resources vs from memory, same map. OFFLINE."""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
import scanner as scan  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"))
    try:
        data, _ = game.request(data=sc.RequestData(unit_type_id=True))
        names = {u.unit_id: u.name for u in data.units}
        obs, _ = game.request(observation=sc.RequestObservation())
        api = [(names[u.unit_type], u.pos) for u in obs.observation.raw_data.units if u.owner == 16]
        print("API neutral kinds:", Counter(n for n, _ in api).most_common(12))
        print("API bases:", len(scan.find_bases(api)))
        m = memreader.GameMemory(game.process.pid)
        m.search(again=True)
        mem = [(t.kind, scan.Pt(t.x, t.y)) for t in m.things() if t.owner == memreader.NEUTRAL]
        print("memory neutral kinds:", Counter(n for n, _ in mem).most_common(12))
        print("memory bases:", len(scan.find_bases(mem)))
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
