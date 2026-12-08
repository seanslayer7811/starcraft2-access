"""Test the selection panel paths of selpanel.txt in a FRESH offline game
(another map). An SCV is selected, then the Command Center, then nothing:
each path that leads to the health text both times is printed, with the
panel's other labels (holders every 8 bytes around it that hold a string).

    selpaths.py [map]
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q, follow  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def labels(h, holder, span=0x800):
    out = []
    blob = mp.read(h, holder - span, 2 * span)
    for o in range(0, len(blob) - 7, 8):
        v = struct.unpack_from("<Q", blob, o)[0]
        if 0x10000 < v < 0x7FFFFFFFFFFF:
            s = gstr(h, v)
            if s:
                out.append((o - span, s))
    return out


def main():
    mapname = sys.argv[1] if len(sys.argv) > 1 else "Lava Flow"
    with open(os.path.join(HERE, "selpanel.txt")) as f:
        paths = [[int(x, 16) for x in line.split()] for line in f if line.strip()]
    paths = [list(p) for p in {tuple(p) for p in paths}]
    game = ps.start_game(mapname=mapname, steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, _ = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        results = {}
        for label, pos, want in (("SCV", None, "45 / 45"), ("CC", cc.pos, "1500 / 1500")):
            if pos is None:
                obs, _ = game.request(observation=sc.RequestObservation())
                scv = next(u for u in obs.observation.raw_data.units if u.unit_type == 45
                           and (u.pos.x - cc.pos.x) ** 2 + (u.pos.y - cc.pos.y) ** 2 > 16)
                pos = scv.pos
            print(label, "selected:", select_at(game, pos))
            import time
            for _ in range(3):
                game.request(step=sc.RequestStep(count=8))
                time.sleep(0.3)
            for path in paths:
                a = follow(h, lo, path)
                v = gstr(h, q(h, a)) if a else None
                results.setdefault(tuple(path), []).append(v == want)
                if os.environ.get("SHOW"):
                    print("   ", " ".join(hex(x) for x in path), "->", hex(a) if a else None, repr(v))
                if v == want and label == "SCV" and not any(results.get("shown", [])):
                    results["shown"] = [True]
                    print("   panel labels:", labels(h, a))
        # nothing selected: Escape is not in the API; a click on empty ground clears it
        click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
        click.selection_screen_coord.x, click.selection_screen_coord.y = 2, 2
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))
        obs, _ = game.request(observation=sc.RequestObservation())
        print("then selected:", [u.unit_type for u in obs.observation.raw_data.units if u.is_selected])
        good = [p for p, r in results.items() if p != "shown" and all(r)]
        for p in good:
            a = follow(h, lo, list(p))
            print("  good:", " ".join(hex(x) for x in p), "| with nothing selected:",
                  repr(gstr(h, q(h, a)) if a else None))
        print(f"{len(good)} of {len(paths)} paths lead to the health text both times")
    finally:
        game.close()


if __name__ == "__main__":
    main()

