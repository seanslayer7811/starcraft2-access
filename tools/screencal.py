"""How the screen maps to the ground around the camera. OFFLINE, real time,
in the game's window (it comes to the front; this clicks in it).

An SCV is selected (made idle, then the game's own select-idle-worker), the
camera moved onto it, and spots on the screen right-clicked: the SCV's move
order says which ground point each spot is. A projective fit (the camera
looks down at an angle) from screen spots, in units of the window height from
its middle, to ground points relative to the camera is printed for
memplay.SCREEN_TO_GROUND.
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ["REALTIME"] = "1"
import ptrscan as ps  # noqa: E402
import gamewin  # noqa: E402
import mouse  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, ui_pb2, common_pb2  # noqa: E402


def fit_homography(src, dst):
    rows = []
    for (u, v), (x, y) in zip(src, dst):
        rows.append([u, v, 1, 0, 0, 0, -x * u, -x * v, -x])
        rows.append([0, 0, 0, u, v, 1, -y * u, -y * v, -y])
    _, _, vt = np.linalg.svd(np.array(rows))
    h = vt[-1].reshape(3, 3)
    return h / h[2, 2]


def apply(h, u, v):
    x, y, w = h @ np.array([u, v, 1.0])
    return x / w, y / w


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "10000 Feet"), steps=40)
    try:
        hwnd = None
        for _ in range(40):
            hwnd = window_of(game.process.pid)
            if hwnd:
                break
            time.sleep(0.5)
        if len(sys.argv) > 2:
            import ctypes
            ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(hwnd), None, 40, 40, int(sys.argv[1]),
                                              int(sys.argv[2]), 0x14)
            time.sleep(1.5)
        front(hwnd)
        obs, _ = game.request(observation=sc.RequestObservation())
        scv = next(u for u in obs.observation.raw_data.units if u.unit_type == 45)
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            unit_command=raw_pb2.ActionRawUnitCommand(ability_id=3665, unit_tags=[scv.tag])))]))
        time.sleep(0.5)
        from s2clientprotocol import spatial_pb2
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            camera_move=raw_pb2.ActionRawCameraMove(center_world_space=common_pb2.Point(x=scv.pos.x, y=scv.pos.y))))]))
        time.sleep(0.4)
        obs, _ = game.request(observation=sc.RequestObservation())
        cam = obs.observation.raw_data.player.camera
        now = next(u for u in obs.observation.raw_data.units if u.tag == scv.tag)
        click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
        click.selection_screen_coord.x = int((now.pos.x - cam.x) / 24 * 64 + 32)
        click.selection_screen_coord.y = int(32 - (now.pos.y - cam.y) / 24 * 64)
        game.request(action=sc.RequestAction(actions=[sc.Action(
            action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))]))
        time.sleep(0.4)
        obs, _ = game.request(observation=sc.RequestObservation())
        sel = [u for u in obs.observation.raw_data.units if u.is_selected]
        print("selected:", [(u.unit_type, u.tag == scv.tag) for u in sel])
        if not sel:
            return
        me = sel[0]
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            camera_move=raw_pb2.ActionRawCameraMove(center_world_space=common_pb2.Point(x=me.pos.x, y=me.pos.y))))]))
        time.sleep(0.5)
        left, top, w, h = gamewin.client_rect(hwnd)
        src, dst = [], []
        for fv in (-0.25, -0.15, -0.05, 0.05, 0.15, 0.25):
            for fu in (-0.5, -0.3, -0.1, 0.1, 0.3, 0.5):
                px, py = w / 2 + fu * h, h / 2 + fv * h
                if not gamewin.is_foreground(hwnd):
                    front(hwnd)
                obs, _ = game.request(observation=sc.RequestObservation())
                cam = obs.observation.raw_data.player.camera
                mouse.tap(left + px, top + py, right=True)
                time.sleep(0.3)
                obs, _ = game.request(observation=sc.RequestObservation())
                u = next((x for x in obs.observation.raw_data.units if x.tag == me.tag), None)
                if u is None or not u.orders or u.orders[0].ability_id not in (16, 1, 3794):
                    print(f"   {fu},{fv}: no move order {[o.ability_id for o in u.orders] if u else None}")
                    continue
                t = u.orders[0].target_world_space_pos
                if t.x == 0 and t.y == 0:
                    continue          # on a unit: no ground point
                src.append((fu, fv))
                dst.append((t.x - cam.x, t.y - cam.y))
        print(f"window {w}x{h}: {len(src)} spots")
        if len(src) < 8:
            return
        hm = fit_homography(src, dst)
        for _ in range(3):      # drop spots the fit cannot explain (a cliff, a unit in the way)
            err = [np.hypot(*(np.array(apply(hm, *s)) - np.array(d))) for s, d in zip(src, dst)]
            keep = [k for k, e in enumerate(err) if e < max(0.5, 3 * float(np.median(err)))]
            if len(keep) == len(src) or len(keep) < 8:
                break
            print(f"   dropping {[src[k] for k in range(len(src)) if k not in keep]}")
            src = [src[k] for k in keep]
            dst = [dst[k] for k in keep]
            hm = fit_homography(src, dst)
        err = [np.hypot(*(np.array(apply(hm, *s)) - np.array(d))) for s, d in zip(src, dst)]
        print("SCREEN_TO_GROUND =", [[round(float(x), 6) for x in row] for row in hm])
        print(f"fit error: mean {np.mean(err):.3f}, most {max(err):.3f} ground units")
        inv = np.linalg.inv(hm)
        u0, v0 = apply(inv, 0.0, 0.0)
        print(f"the camera's point shows at {0.5 + u0 * h / w:.4f}, {0.5 + v0:.4f} of the window")
        for s, d in list(zip(src, dst)):
            print("   ", s, [round(x, 2) for x in d])
    finally:
        game.close()


if __name__ == "__main__":
    main()
