"""Map the command buttons' rectangles (interface units) to window pixels by
clicking. OFFLINE, REALTIME; the game's window comes to the front and this
clicks in it. An idle SCV is selected; spots over the lower right are
clicked; the card read from memory says what the click did:
  build card (button 0 = CommandCenter)  -> button 10 (Build)
  advanced build card                     -> button 11
  Cancel at button 14 (targeting)         -> Move 0, Patrol 3, Attack 4, Gather 5, Repair 12
Then the SCV is selected again (that resets the card). The buttons' pixel
middles against their rectangles' middles give pixels = a * units + b.

    cardclick.py [w h]
"""
import ctypes
import os
import struct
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
        rects = {k: struct.unpack("<ffff", mp.read(h, f + 0xa8, 16)) for k, f in frames.items()}

        def select_scv():
            o, _ = game.request(observation=sc.RequestObservation())
            cam = o.observation.raw_data.player.camera
            me = next(u for u in o.observation.raw_data.units if u.tag == scv.tag)
            click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
            click.selection_screen_coord.x = int((me.pos.x - cam.x) / 24 * 64 + 32)
            click.selection_screen_coord.y = int(32 - (me.pos.y - cam.y) / 24 * 64)
            game.request(action=sc.RequestAction(actions=[sc.Action(
                action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))]))
            time.sleep(0.25)

        def card():
            return {k: idof(h, f + 0x380) for k, f in frames.items()
                    if mp.read(h, f + 0x48, 1)[0] & 0x23 == 0x23}

        select_scv()
        home = card()
        print(f"window {w}x{hgt}; SCV card {home}")
        hits = []
        for fy in np.arange(0.74, 0.995, 0.03):
            for fx in np.arange(0.60, 0.995, 0.02):
                if not gamewin.is_foreground(hwnd):
                    front(hwnd)
                px, py = int(fx * w), int(fy * hgt)
                mouse.tap(left + px, top + py)
                time.sleep(0.15)
                now = card()
                if os.environ.get('DEBUG') and fy > 0.85 and fx > 0.8:
                    print(f'   {fx:.2f},{fy:.2f} fg {gamewin.is_foreground(hwnd)}:', now)
                what = None
                if now.get(0) == "CommandCenter":
                    what = 10
                elif now.get(14) == "Cancel" and home.get(14) != "Cancel":
                    what = "cancel"
                elif now != home and now.get(0) not in (None, "Move"):
                    what = 11
                if what is not None:
                    hits.append((px, py, what))
                    select_scv()
                    if card() != home:
                        time.sleep(0.3)
                        select_scv()
        print(len(hits), "spots did something")
        res = {}
        for k in (10, 11):
            pts = [(x, y) for x, y, wh in hits if wh == k]
            if pts:
                res[k] = (np.mean([p[0] for p in pts]), np.mean([p[1] for p in pts]))
        cancel = [(x, y) for x, y, wh in hits if wh == "cancel"]
        print("build", res.get(10), "advanced", res.get(11), "cancel spots", len(cancel))
        if 10 in res and 11 in res and cancel:
            t, l, b, r = rects[10]
            t1, l1, b1, r1 = rects[11]
            ax = (res[11][0] - res[10][0]) / ((l1 + r1) / 2 - (l + r) / 2)
            bx = res[10][0] - ax * (l + r) / 2
            top_row = min(y for x, y in cancel)
            row0 = [(x, y) for x, y in cancel if y - top_row < 0.03 * hgt and x < res[10][0] + 0.3 * abs(ax) * 60]
            y0 = np.mean([y for x, y in row0])
            t0, _, b0_, _ = rects[0]
            ay = (res[10][1] - y0) / ((t + b) / 2 - (t0 + b0_) / 2)
            by = res[10][1] - ay * (t + b) / 2
            print(f"x pixels = {ax:.5f} * units + {bx:.1f};  y pixels = {ay:.5f} * units + {by:.1f}")
            print(f"per window height: ax {ax / hgt:.6f} ay {ay / hgt:.6f}; bx from the right {(bx - w) / hgt:.5f},"
                  f" from the left {bx / hgt:.5f}; by {by / hgt:.5f}")
            for k in (0, 1, 5, 14):
                t, l, b, r = rects[k]
                print(f"  button {k}: pixel middle {ax * (l + r) / 2 + bx:.0f},{ay * (t + b) / 2 + by:.0f}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
