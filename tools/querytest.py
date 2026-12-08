"""Does a real-time game answer placement and pathing queries?
Tries them with and without the worker as the placing unit, a few times."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import sc2api  # noqa: E402
import maplist  # noqa: E402
import play  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import error_pb2, query_pb2, raw_pb2  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402


def main():
    realtime = "--step" not in sys.argv
    name, path = next((n, p) for n, p in maplist.melee_maps() if n.startswith("Ohana"))
    game = sc2api.Game(fullscreen=False)
    try:
        game.connect()
        game.request(create_game=sc.RequestCreateGame(
            local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
            player_setup=[sc.PlayerSetup(type=sc.Participant, race=common.Terran),
                          sc.PlayerSetup(type=sc.Computer, race=common.Zerg, difficulty=sc.VeryEasy)],
            realtime=realtime))
        game.request(join_game=sc.RequestJoinGame(race=common.Terran, options=play.interface_options()))
        for attempt in range(4):
            if not realtime:
                game.request(step=sc.RequestStep(count=4))
            obs, _ = game.request(observation=sc.RequestObservation())
            units = obs.observation.raw_data.units
            scv = next(u for u in units if u.unit_type == 45 and u.alliance == raw_pb2.Self)
            cc = next(u for u in units if u.unit_type == 18)
            spot = common.Point2D(x=cc.pos.x - 8, y=cc.pos.y + 6)
            for tag in (scv.tag, 0):
                reply, _ = game.request(query=query_pb2.RequestQuery(placements=[
                    query_pb2.RequestQueryBuildingPlacement(ability_id=319, target_pos=spot,
                                                            placing_unit_tag=tag)],
                    ignore_resource_requirements=True))
                print(f"loop {obs.observation.game_loop} placement tag={'scv' if tag else 'none'}:",
                      error_pb2.ActionResult.Name(reply.placements[0].result))
            reply, _ = game.request(query=query_pb2.RequestQuery(pathing=[
                query_pb2.RequestQueryPathing(unit_tag=scv.tag, end_pos=spot)]))
            print("  pathing:", reply.pathing[0].distance)
            reply, _ = game.request(query=query_pb2.RequestQuery(
                abilities=[query_pb2.RequestQueryAvailableAbilities(unit_tag=scv.tag)]))
            print("  abilities:", len(reply.abilities[0].abilities) if reply.abilities else None)
            time.sleep(1.5)
    finally:
        game.close()


if __name__ == "__main__":
    main()
