"""Check that camera moves and point selection work through the API:
move the camera onto the town hall, click it (select), then onto a worker."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import sc2api  # noqa: E402
import maplist  # noqa: E402
from s2clientprotocol import common_pb2 as common  # noqa: E402
from s2clientprotocol import raw_pb2, spatial_pb2  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

FEATURE = 64


def act(game, *actions):
    done, _ = game.request(action=sc.RequestAction(actions=list(actions)))
    return list(done.result)


def camera(x, y):
    a = sc.Action()
    a.action_raw.camera_move.center_world_space.x = x
    a.action_raw.camera_move.center_world_space.y = y
    return a


def click(kind=spatial_pb2.ActionSpatialUnitSelectionPoint.Select):
    a = sc.Action()
    p = a.action_feature_layer.unit_selection_point
    p.selection_screen_coord.x = FEATURE // 2
    p.selection_screen_coord.y = FEATURE // 2
    p.type = kind
    return a


def look(game):
    game.request(step=sc.RequestStep(count=2))
    obs, _ = game.request(observation=sc.RequestObservation())
    return obs.observation


def main():
    name, path = next((n, p) for n, p in maplist.melee_maps() if n.startswith("Ohana"))
    game = sc2api.Game(fullscreen=False)
    try:
        game.connect()
        game.request(create_game=sc.RequestCreateGame(
            local_map=sc.LocalMap(map_path=maplist.playable_path(name, path)),
            player_setup=[sc.PlayerSetup(type=sc.Participant, race=common.Terran),
                          sc.PlayerSetup(type=sc.Computer, race=common.Zerg, difficulty=sc.VeryEasy)],
            realtime=False))
        setup = spatial = sc.SpatialCameraSetup(width=24)
        spatial.resolution.x = spatial.resolution.y = FEATURE
        spatial.minimap_resolution.x = spatial.minimap_resolution.y = FEATURE
        game.request(join_game=sc.RequestJoinGame(race=common.Terran, options=sc.InterfaceOptions(
            raw=True, score=True, feature_layer=setup)))
        o = look(game)
        mine = [u for u in o.raw_data.units if u.alliance == raw_pb2.Self]
        hall = next(u for u in mine if u.unit_type == 18)   # CommandCenter
        scv = next(u for u in mine if u.unit_type == 45)
        print("camera before", o.raw_data.player.camera)
        print("move", act(game, camera(hall.pos.x, hall.pos.y)))
        o = look(game)
        print("camera after", o.raw_data.player.camera.x, o.raw_data.player.camera.y, "hall", hall.pos.x, hall.pos.y)
        print("click", act(game, click()))
        o = look(game)
        print("selected:", [(u.unit_type, u.tag == hall.tag) for u in o.raw_data.units if u.is_selected])
        print("move", act(game, camera(scv.pos.x, scv.pos.y)), "click", act(game, click()))
        o = look(game)
        print("selected:", [(u.unit_type, u.tag == scv.tag) for u in o.raw_data.units if u.is_selected])
        print("all type", act(game, click(spatial_pb2.ActionSpatialUnitSelectionPoint.AllType)))
        o = look(game)
        print("selected:", sum(1 for u in o.raw_data.units if u.is_selected), "units")
        a = sc.Action()
        a.action_ui.select_army.selection_add = False
        print("army", act(game, a))
        o = look(game)
        print("selected after F2:", sum(1 for u in o.raw_data.units if u.is_selected))
        print("on screen:", sum(1 for u in o.raw_data.units if u.is_on_screen))
    finally:
        game.close()


if __name__ == "__main__":
    main()
