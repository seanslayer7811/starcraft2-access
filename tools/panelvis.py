"""What tells that the one-unit panel (name, health) is shown? OFFLINE,
stepped. The Command Center is selected (one unit: the panel shows its name
and health), then every SCV with a box (a group: the panel shows wireframes,
the labels keep the old text). The health label object and the objects on the
path to it are read in both states; bytes that changed are printed. Then the
CC alone again, to see which went back.
"""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402

PATH = [0x402c608, 0x3b0, 0x140, 0x1d8, 0x28]
SPAN = 0x400


def settle(game):
    if os.environ.get("REALTIME"):
        time.sleep(1.0)
        return
    for _ in range(3):
        game.request(step=sc.RequestStep(count=8))
        time.sleep(0.3)


def objects(h, lo):
    """[(name, address)] of the objects along the path, the label last."""
    out = []
    p = lo + PATH[0]
    for k, o in enumerate(PATH[1:]):
        v = q(h, p)
        out.append((f"step{k + 1}", v))
        p = v + o
    out.append(("label", p - 0x28))
    out.append(("name label", p - 0x28 - 0x300))
    return out


def dump(h, objs):
    return {n: mp.read(h, a, SPAN) for n, a in objs}


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, _ = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        states = []
        print("one:", select_at(game, cc.pos))
        settle(game)
        objs = objects(h, lo)
        print([(n, hex(a)) for n, a in objs])
        states.append(("CC", dump(h, objs)))
        box = spatial_pb2.ActionSpatialUnitSelectionRect(selection_add=False)
        r = box.selection_screen_coord.add()
        r.p0.x, r.p0.y, r.p1.x, r.p1.y = 0, 0, 63, 63
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_rect=box))
        settle(game)
        obs, _ = game.request(observation=sc.RequestObservation())
        print("group:", [u.unit_type for u in obs.observation.raw_data.units if u.is_selected])
        states.append(("group", dump(h, objs)))
        print("one:", select_at(game, cc.pos))
        settle(game)
        states.append(("CC again", dump(h, objs)))
        a = q(h, objs[-2][1] + 0x28)
        print("health label text now:", repr(gstr(h, a)))
        for n, _ in objs:
            one, grp, again = (s[1][n] for s in states)
            m = min(len(one), len(grp), len(again))
            ch = [i for i in range(m) if one[i] != grp[i] and one[i] == again[i]]
            if ch:
                print(f"{n}: changed for the group and back: "
                      + ", ".join(f"{i:#x} {one[i]}->{grp[i]}" for i in ch[:24]))
    finally:
        game.close()


if __name__ == "__main__":
    main()
