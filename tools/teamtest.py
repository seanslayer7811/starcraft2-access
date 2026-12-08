"""How the bot API sets teams: you and three A.I.s on a four-player map.

    teamtest.py [map name] [number of A.I.s]

Prints each player and which side its units are on as you see them (Ally or
Enemy). Windowed, not realtime; reads data only.
"""
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import sc2api  # noqa: E402
import maplist  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402

ALLIANCE = {raw_pb2.Self: "Self", raw_pb2.Ally: "Ally", raw_pb2.Enemy: "Enemy", raw_pb2.Neutral: "Neutral"}


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else "Lava Flow"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    maps = maplist.melee_maps()
    name, path = next(((n, p) for n, p in maps if n.lower().startswith(want.lower())), maps[0])
    print("map", name)
    game = sc2api.Game(fullscreen=False)
    try:
        game.connect()
        setup = [sc.PlayerSetup(type=sc.Participant, race=common.Terran)]
        setup += [sc.PlayerSetup(type=sc.Computer, race=common.Zerg, difficulty=sc.VeryEasy)
                  for _ in range(count)]
        created, _ = game.request(create_game=sc.RequestCreateGame(
            local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
            player_setup=setup, realtime=False, disable_fog=True))
        print("create:", created.error, created.error_details)
        if created.HasField("error"):
            return
        joined, _ = game.request(join_game=sc.RequestJoinGame(
            race=common.Terran, options=sc.InterfaceOptions(raw=True)))
        print("join:", joined.error, "player", joined.player_id)
        info, _ = game.request(game_info=sc.RequestGameInfo())
        print("players", [(p.player_id, p.type, p.race_requested) for p in info.player_info])
        print("starts", len(info.start_raw.start_locations))
        game.request(step=sc.RequestStep(count=16))
        obs, _ = game.request(observation=sc.RequestObservation())
        seen = Counter((u.owner, ALLIANCE.get(u.alliance)) for u in obs.observation.raw_data.units
                       if u.alliance != raw_pb2.Neutral)
        print("owner, side:", sorted(seen.items()))
    finally:
        game.close()


if __name__ == "__main__":
    t = time.time()
    main()
    print("done after", round(time.time() - t), "s")
