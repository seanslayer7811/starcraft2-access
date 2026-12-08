"""Paths to the selection panel's health text that hold in two games. OFFLINE.
In each game an SCV gets 33 health and is clicked on the screen layer; the
"33 / 45" text's holder is found and every chain to it (LEVELS, REACH).
Chains in both games: selpath_good.txt.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uitext import pointers_to  # noqa: E402
from uicommon import all_chains  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, raw_pb2, spatial_pb2  # noqa: E402


def select_hurt_scv(game):
    obs, _ = game.request(observation=sc.RequestObservation())
    scvs = [u for u in obs.observation.raw_data.units if u.alliance == raw_pb2.Self and u.unit_type == 45]
    for scv in scvs[:6]:
        _select(game, scv)
        obs, _ = game.request(observation=sc.RequestObservation())
        if obs.observation.ui_data.HasField("single"):
            return True
    return False


def _select(game, scv):
    game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(
        unit_value=debug_pb2.DebugSetUnitValue(unit_value=debug_pb2.DebugSetUnitValue.Life,
                                               value=33.0, unit_tag=scv.tag))]))
    game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
        unit_command=raw_pb2.ActionRawUnitCommand(ability_id=3665, unit_tags=[scv.tag])))]))
    game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
        camera_move=raw_pb2.ActionRawCameraMove(center_world_space=scv.pos)))]))
    game.request(step=sc.RequestStep(count=4))
    obs, _ = game.request(observation=sc.RequestObservation())
    cam = obs.observation.raw_data.player.camera
    now = next(u for u in obs.observation.raw_data.units if u.tag == scv.tag)
    click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
    click.selection_screen_coord.x = int((now.pos.x - cam.x) / 24 * 64 + 32)
    click.selection_screen_coord.y = int(32 - (now.pos.y - cam.y) / 24 * 64)
    game.request(action=sc.RequestAction(actions=[sc.Action(
        action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))]))
    game.request(step=sc.RequestStep(count=8))


def one_game(mapname):
    game = ps.start_game(mapname=mapname)
    try:
        select_hurt_scv(game)
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objs = [base + m.start() - 0x10 for base, data, _ in blobs
                for m in re.finditer(rb"[\x05-\xff]\x00\x00\x00\x81\x00\x00\x0033 / 45\x00", data)]
        holders = [a for a, t, off in pointers_to(blobs, [o - 8 for o in objs], 0)
                   if not lo <= a < hi and a < 0x7FF000000000]
        print(f" {mapname}: holders {[hex(a) for a in holders]}")
        return all_chains(blobs, holders[0], lo, hi) if holders else set()
    finally:
        game.close()


def main():
    a = one_game("10000 Feet")
    b = one_game("Lava Flow")
    both = sorted(a & b, key=len)
    print(f"\n{len(both)} chains in both games")
    for c in both[:12]:
        print("  SC2_x64.exe+" + hex(c[0]) + "".join(f" -> +{hex(o)}" for o in c[1:]))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "selpath_good.txt"), "w") as f:
        for c in both:
            f.write(" ".join(hex(x) for x in c) + "\n")


if __name__ == "__main__":
    main()
