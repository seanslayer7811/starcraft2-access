"""Does actor+0x6ac..0x6b3 follow the selection, given time? OFFLINE, stepped,
with the game rendering between steps (settle). Prints, for each state, the
u32s at +0x6ac and +0x6b0 of the Command Center and of the SCVs (selected by
the API or not)."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402


def state(game, mem, label):
    obs, _ = game.request(observation=sc.RequestObservation())
    api = obs.observation.raw_data.units
    things = [t for t in mem.things(every=True) if t.owner == memreader.SELF and t.kind]
    rows = []
    for t in things:
        u = min(api, key=lambda u: (u.pos.x - t.x) ** 2 + (u.pos.y - t.y) ** 2)
        b = mem.read(t.tag, 0x6c0)
        a, c = struct.unpack_from("<II", b, 0x6ac)
        rows.append((t.kind, u.is_selected, f"{a:#x}", f"{c:#x}"))
    print(label)
    for r in sorted(set(rows)):
        print("   ", r, rows.count(r))


def main():
    game = ps.start_game(steps=40)
    try:
        mem = memreader.GameMemory(game.process.pid)
        mem.search(again=True)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        state(game, mem, "start")
        select_at(game, cc.pos)
        settle(game)
        state(game, mem, "CC selected")
        box = spatial_pb2.ActionSpatialUnitSelectionRect(selection_add=False)
        r = box.selection_screen_coord.add()
        r.p0.x, r.p0.y, r.p1.x, r.p1.y = 0, 0, 63, 63
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_rect=box))
        settle(game)
        settle(game)
        state(game, mem, "SCVs selected")
        select_at(game, cc.pos)
        settle(game)
        settle(game)
        state(game, mem, "CC selected again")
        mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
