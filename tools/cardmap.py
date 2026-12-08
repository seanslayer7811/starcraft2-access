"""A map of what left clicks over the bottom of the window do, with an idle
SCV selected. OFFLINE, REALTIME; clicks in the game's window.
  B build card, A advanced build card, C Cancel shown (targeting),
  S the selection changed, . nothing, ? other card change
After anything but '.', the SCV is selected again.

    cardmap.py [w h]
"""
import ctypes
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ["REALTIME"] = "1"
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import gamewin  # noqa: E402
import mouse  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act  # noqa: E402
from cardprobe import instances  # noqa: E402
from cardslots import idof  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, debug_pb2, spatial_pb2  # noqa: E402

BUTTON = 0x2d83090
user32 = ctypes.windll.user32


def main():
    game = ps.start_game(steps=60)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        hwnd = None
        for _ in range(40):
            hwnd = window_of(game.process.pid)
            if hwnd:
                break
            time.sleep(0.5)
        if len(sys.argv) > 2:
            user32.SetWindowPos(ctypes.c_void_p(hwnd), None, 20, 20, int(sys.argv[1]), int(sys.argv[2]), 0x14)
            time.sleep(2)
        front(hwnd)
        left, top, w, hgt = gamewin.client_rect(hwnd)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        ws = [u for u in units if u.unit_type == 45]
        mid = (sum(u.pos.x for u in ws) / len(ws), sum(u.pos.y for u in ws) / len(ws))
        spot = common_pb2.Point2D(x=2 * cc.pos.x - mid[0], y=2 * cc.pos.y - mid[1])
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=45, owner=1, pos=spot, quantity=1))]))
        time.sleep(0.5)
        obs, _ = game.request(observation=sc.RequestObservation())
        scv = min((u for u in obs.observation.raw_data.units if u.unit_type == 45),
                  key=lambda u: (u.pos.x - spot.x) ** 2 + (u.pos.y - spot.y) ** 2)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=scv.pos.x, y=scv.pos.y))))
        time.sleep(0.5)
        frames = {}
        for f in instances(h, lo + BUTTON):
            n = gstr(h, q(h, q(h, f + 8) + 0x58)) or ""
            if n.startswith("CommandButton"):
                frames[int(n[13:])] = f

        def selected():
            o, _ = game.request(observation=sc.RequestObservation())
            return [u.tag for u in o.observation.raw_data.units if u.is_selected]

        def select_scv():
            o, _ = game.request(observation=sc.RequestObservation())
            cam = o.observation.raw_data.player.camera
            me = next(u for u in o.observation.raw_data.units if u.tag == scv.tag)
            click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
            click.selection_screen_coord.x = int((me.pos.x - cam.x) / 24 * 64 + 32)
            click.selection_screen_coord.y = int(32 - (me.pos.y - cam.y) / 24 * 64)
            game.request(action=sc.RequestAction(actions=[sc.Action(
                action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))]))
            time.sleep(0.35)

        def card():
            return {k: idof(h, f + 0x380) for k, f in sorted(frames.items())
                    if mp.read(h, f + 0x48, 1)[0] & 0x23 == 0x23}

        select_scv()
        home = card()
        print(f"window {w}x{hgt} at {left},{top}; home card {home}")
        rows = []
        for fy in np.arange(0.70, 1.0, 0.025):
            line = ""
            for fx in np.arange(0.01, 1.0, 0.025):
                if not gamewin.is_foreground(hwnd):
                    front(hwnd)
                mouse.tap(left + fx * w, top + fy * hgt)
                time.sleep(0.12)
                now = card()
                if now.get(0) == "CommandCenter":
                    ch = "B"
                elif now.get(14) == "Cancel" or (now.get(14) and not home.get(14)):
                    ch = "C"
                elif now != home and selected() == [scv.tag]:
                    ch = "A" if any(v in ("Factory", "Starport", "Armory") for v in now.values()) else "?"
                elif selected() != [scv.tag]:
                    ch = "S"
                else:
                    ch = "."
                if ch != ".":
                    select_scv()
                line += ch
            rows.append((fy, line))
            print(f"{fy:.3f} {line}", flush=True)
        print("columns: fx = 0.01 + 0.025 * k")
    finally:
        game.close()


if __name__ == "__main__":
    main()
