"""Start a game through the API (windowed, not realtime) and print what it sees.

    apitest.py [map name] [race]

Checks that a cached map loads by path, then lists the map's start places,
size and the units the player sees after a few steps.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import sc2api  # noqa: E402
import maplist  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else ""
    race = getattr(common, sys.argv[2]) if len(sys.argv) > 2 else common.Terran
    maps = maplist.melee_maps()
    name, path = next(((n, p) for n, p in maps if n.lower().startswith(want.lower())), maps[0])
    print("map", name, path)
    t = time.time()
    game = sc2api.Game(fullscreen=False)
    try:
        game.connect()
        print("connected after", round(time.time() - t), "s")
        created, _ = game.request(create_game=sc.RequestCreateGame(
            local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
            player_setup=[sc.PlayerSetup(type=sc.Participant, race=race),
                          sc.PlayerSetup(type=sc.Computer, race=common.Random, difficulty=sc.VeryEasy)],
            realtime=False))
        print("create:", created.error, created.error_details)
        joined, _ = game.request(join_game=sc.RequestJoinGame(
            race=race, options=sc.InterfaceOptions(raw=True, score=True)))
        print("join:", joined.error, joined.error_details, "player", joined.player_id)
        info, _ = game.request(game_info=sc.RequestGameInfo())
        print("map name", info.map_name, "size", info.start_raw.map_size)
        print("starts", [(p.x, p.y) for p in info.start_raw.start_locations])
        game.request(step=sc.RequestStep(count=8))
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        print("units", len(units), "loop", obs.observation.game_loop)
        print("selected", [u.tag for u in units if u.is_selected])
    finally:
        game.close()
    print("done after", round(time.time() - t), "s")


if __name__ == "__main__":
    main()

