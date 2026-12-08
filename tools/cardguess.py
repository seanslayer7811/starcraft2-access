"""Test: interface units = 1200 per window height from the top left? OFFLINE,
REALTIME; clicks in the game's window. An idle SCV selected; the Build
button's middle (units * H / 1200) is clicked, the card printed; then the
SCV reselected and Move clicked; Cancel expected at 14.

    cardguess.py [w h] [scale]
"""
import ctypes
import os
import struct
import sys
import time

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

        def select_scv():
            o, _ = game.request(observation=sc.RequestObservation())
            cam = o.observation.raw_data.player.camera
            me = next(u for u in o.observation.raw_data.units if u.tag == scv.tag)
            click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
            click.selection_screen_coord.x = int((me.pos.x - cam.x) / 24 * 64 + 32)
            click.selection_screen_coord.y = int(32 - (me.pos.y - cam.y) / 24 * 64)
            game.request(action=sc.RequestAction(actions=[sc.Action(
                action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))]))
            time.sleep(0.4)

        def card():
            return {k: idof(h, f + 0x380) for k, f in sorted(frames.items())
                    if mp.read(h, f + 0x48, 1)[0] & 0x23 == 0x23}

        scale = hgt / float(sys.argv[3] if len(sys.argv) > 3 else 1200)

        def middle(k):
            t, l, b, r = struct.unpack("<ffff", mp.read(h, frames[k] + 0xa8, 16))
            return left + (l + r) / 2 * scale, top + (t + b) / 2 * scale

        print(f"window {w}x{hgt}")
        for k in (10, 0, 11):
            select_scv()
            front(hwnd)
            x, y = middle(k)
            print(f"button {k} at {x - left:.0f},{y - top:.0f} ({(x - left) / w:.3f}, {(y - top) / hgt:.3f})")
            mouse.click(x, y)
            time.sleep(0.4)
            print("   card now:", card())
        import keys
        select_scv()
        front(hwnd)
        keys.press(ord("B"))
        time.sleep(0.5)
        print("after the B key:", card())
        keys.press(0x1B)
        time.sleep(0.3)
        print("after Escape:", card())
    finally:
        game.close()


if __name__ == "__main__":
    main()
