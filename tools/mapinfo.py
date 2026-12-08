"""data/mapinfo.json: for every melee map in the Battle.net cache, what the
gameplay keys need in the official game and cannot read from it: the map's
name, playable area (for clicks on the minimap) and start places. The map in
a match is recognised by its mineral fields' places (also saved). OFFLINE,
one bot-API game per map (about 15 s each); maps already done are kept.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import sc2api  # noqa: E402
import maplist  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "mapinfo.json")


def one(game, name, path):
    game.request(create_game=sc.RequestCreateGame(
        local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
        player_setup=[sc.PlayerSetup(type=sc.Participant, race=common.Terran),
                      sc.PlayerSetup(type=sc.Computer, race=common.Zerg, difficulty=sc.VeryEasy)],
        realtime=False))
    game.request(join_game=sc.RequestJoinGame(race=common.Terran, options=sc.InterfaceOptions(raw=True)))
    game.request(step=sc.RequestStep(count=2))
    info, _ = game.request(game_info=sc.RequestGameInfo())
    data, _ = game.request(data=sc.RequestData(unit_type_id=True))
    names = {u.unit_id: u.name for u in data.units}
    obs, _ = game.request(observation=sc.RequestObservation())
    raw = info.start_raw
    me = next((u.pos for u in obs.observation.raw_data.units if u.alliance == 1 and u.unit_type in (18, 59, 86)), None)
    starts = [[p.x, p.y] for p in raw.start_locations]
    if me is not None:
        starts.append([me.x, me.y])
    minerals = sorted([round(u.pos.x, 1), round(u.pos.y, 1)] for u in obs.observation.raw_data.units
                      if "MineralField" in names.get(u.unit_type, ""))
    game.request(leave_game=sc.RequestLeaveGame())
    return {"name": info.map_name, "area": [raw.playable_area.p0.x, raw.playable_area.p0.y,
                                            raw.playable_area.p1.x, raw.playable_area.p1.y],
            "size": [raw.map_size.x, raw.map_size.y], "starts": starts, "minerals": minerals}


def main():
    try:
        with open(OUT, encoding="utf-8") as f:
            done = json.load(f)
    except (OSError, ValueError):
        done = {}
    maps = [(n, p) for n, p in maplist.melee_maps() if n not in done]
    print(f"{len(maps)} maps to do")
    game = None
    for n, (name, path) in enumerate(maps, 1):
        if game is None:
            game = sc2api.Game(fullscreen=False)
            game.connect()
        try:
            done[name] = one(game, name, path)
            print(f"{n}/{len(maps)} {name}: area {done[name]['area']}, starts {len(done[name]['starts'])}, "
                  f"minerals {len(done[name]['minerals'])}", flush=True)
        except Exception as e:
            print(f"{n}/{len(maps)} {name}: {e}", flush=True)
            try:
                game.close()
            except Exception:
                pass
            game = None
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(done, f)
    if game is not None:
        game.close()


if __name__ == "__main__":
    main()
