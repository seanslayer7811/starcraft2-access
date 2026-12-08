"""src/memplay.py against an OFFLINE game, without speech: what each key says.
Fog on (as in a real match). MAP, ENEMY env as ptrscan."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memplay  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, common_pb2  # noqa: E402

memplay.speak = lambda text, interrupt=True: print("   SAY:", text)


def keys(match, names):
    for k in names:
        print(f" [{k}]")
        getattr(match, "do_" + k)()


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"), no_fog=False, steps=60)
    try:
        match = memplay.MemMatch(game.process.pid, None)
        match.mem.search(again=True)
        match._update()
        match._update()
        keys(match, ["resources", "time", "units", "buildings", "enemies", "army", "camera"])
        keys(match, ["category_next"] + ["item_next"] * 3 + ["category_next", "sub_next", "item_next",
                                                             "category_next", "category_next", "item_next",
                                                             "category_next", "sub_next", "information"])
        # Things happen: marines made, SCVs killed, enemy zerglings come to the main.
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        scvs = [u.tag for u in obs.observation.raw_data.units if u.unit_type == 45][:2]
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
                unit_type=48, owner=1, pos=common_pb2.Point2D(x=cc.pos.x + 5, y=cc.pos.y), quantity=4)),
            debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
                unit_type=105, owner=2, pos=common_pb2.Point2D(x=cc.pos.x - 6, y=cc.pos.y - 6), quantity=3)),
            debug_pb2.DebugCommand(kill_unit=debug_pb2.DebugKillUnit(tag=scvs))]))
        game.request(step=sc.RequestStep(count=10))
        obs, _ = game.request(observation=sc.RequestObservation())
        from collections import Counter
        print("API now:", Counter((u.owner, u.unit_type, u.display_type) for u in obs.observation.raw_data.units
                                  if u.owner != 16))
        match.mem.search(again=True)
        match._update()
        keys(match, ["units", "enemies", "army", "category_prev", "category_prev", "item_next"])
        match.mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
