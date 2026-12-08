"""memreader.selection() in a fresh OFFLINE game (stepped; RACE, MAP): the
town hall, a worker, all workers on the screen, then a worker that is killed
while selected."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2, debug_pb2  # noqa: E402

HALL = {"Protoss": 59, "Terran": 18, "Zerg": 86}
WORKER = {"Protoss": 84, "Terran": 45, "Zerg": 104}


def main():
    race = os.environ.get("RACE", "Terran")
    game = ps.start_game(mapname=os.environ.get("MAP", "Lava Flow"), steps=40)
    try:
        mem = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        hall = next(u for u in units if u.unit_type == HALL[race])
        worker = next(u for u in units if u.unit_type == WORKER[race]
                      and (u.pos.x - hall.pos.x) ** 2 + (u.pos.y - hall.pos.y) ** 2 > 12)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=hall.pos.x, y=hall.pos.y))))
        print("before anything:", mem.selection())
        for u in (hall, worker):
            sel = select_at(game, u.pos)
            settle(game)
            print(f"selected {sel}: {mem.selection()}")
        box = spatial_pb2.ActionSpatialUnitSelectionRect(selection_add=False)
        r = box.selection_screen_coord.add()
        r.p0.x, r.p0.y, r.p1.x, r.p1.y = 0, 0, 63, 63
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_rect=box))
        settle(game)
        print("group:", mem.selection())
        sel = select_at(game, worker.pos)
        settle(game)
        print(f"selected {sel}: {mem.selection()}")
        obs, _ = game.request(observation=sc.RequestObservation())
        tags = [u.tag for u in obs.observation.raw_data.units if u.is_selected]
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(
            kill_unit=debug_pb2.DebugKillUnit(tag=tags))]))
        settle(game)
        obs, _ = game.request(observation=sc.RequestObservation())
        print("after it died, API selected", [u.unit_type for u in obs.observation.raw_data.units
                                               if u.is_selected], ":", mem.selection())
        mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
