"""Which field says a drawn thing is shown or hidden by the fog? OFFLINE,
fog ON. Visible: your SCVs, enemy zerglings made next to your base (in
sight). Hidden: the enemy's drones at its own base (the API does not list
them). Byte and float fields that separate the two groups are printed.
"""
import os
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, common_pb2  # noqa: E402

SPAN = 0x600


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"), no_fog=False)
    try:
        m = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=105, owner=2, pos=common_pb2.Point2D(x=cc.pos.x, y=cc.pos.y - 7), quantity=6))]))
        game.request(step=sc.RequestStep(count=6))
        obs, _ = game.request(observation=sc.RequestObservation())
        api = obs.observation.raw_data.units
        m.search(again=True)
        things = m.things()
        seen = lambda t: any(abs(t.x - u.pos.x) < 0.3 and abs(t.y - u.pos.y) < 0.3 for u in api)
        visible = [t for t in things if t.kind in ("SCV", "Zergling") and seen(t)]
        hidden = [t for t in things if t.kind == "Drone" and not seen(t)]
        print(f"visible {Counter(t.kind for t in visible)}, hidden {Counter(t.kind for t in hidden)}")
        objs = {t.tag: m.read(t.tag, SPAN) for t in visible + hidden}
        vis_vals, hid_vals = defaultdict(set), defaultdict(set)
        for t in visible:
            for off in range(SPAN):
                vis_vals[off].add(objs[t.tag][off])
        for t in hidden:
            for off in range(SPAN):
                hid_vals[off].add(objs[t.tag][off])
        sep = [off for off in range(SPAN) if not vis_vals[off] & hid_vals[off]
               and len(vis_vals[off]) <= 2 and len(hid_vals[off]) <= 2]
        print("bytes that separate them:")
        for off in sep:
            print(f"   obj+{hex(off)}: visible {sorted(vis_vals[off])} hidden {sorted(hid_vals[off])}")
        # floats (alpha?)
        fv, fh = defaultdict(set), defaultdict(set)
        for t in visible:
            for off in range(0, SPAN, 4):
                fv[off].add(round(struct.unpack_from("<f", objs[t.tag], off)[0], 3))
        for t in hidden:
            for off in range(0, SPAN, 4):
                fh[off].add(round(struct.unpack_from("<f", objs[t.tag], off)[0], 3))
        print("floats that separate them:", [(hex(o), sorted(fv[o]), sorted(fh[o])) for o in range(0, SPAN, 4)
                                             if not fv[o] & fh[o] and len(fv[o]) == 1 and len(fh[o]) == 1][:20])
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
