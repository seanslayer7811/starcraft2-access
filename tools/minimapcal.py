"""Where is the minimap in the game window, and how does it map to the map?
OFFLINE game, windowed; this clicks in its window (it comes to the front).
Spots in the bottom-left of the window are clicked; the bot API says where
the camera went. Spots that moved the camera are on the minimap; a straight
fit gives world units per pixel and the pixel of the map's middle, and from
them the minimap square (side and middle, as shares of the window height,
the way the game's interface scales).

    minimapcal.py [map] [width height]
"""
import ctypes
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import gamewin  # noqa: E402
import mouse  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

user32 = ctypes.windll.user32


def window_of(pid):
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def check(hwnd, _):
        p = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            found.append(hwnd)
        return True
    user32.EnumWindows(check, 0)
    return found[0] if found else None


def front(hwnd):
    user32.keybd_event(0x12, 0, 0, 0)          # Alt lets a program bring a window forward
    user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
    user32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.3)


def camera(game):
    if os.environ.get("REALTIME"):
        time.sleep(0.25)
    else:
        game.request(step=sc.RequestStep(count=2))
    obs, _ = game.request(observation=sc.RequestObservation())
    c = obs.observation.raw_data.player.camera
    return c.x, c.y


def main():
    mapname = sys.argv[1] if len(sys.argv) > 1 else "10000 Feet"
    game = ps.start_game(mapname=mapname)
    try:
        info, _ = game.request(game_info=sc.RequestGameInfo())
        a = info.start_raw.playable_area
        hwnd = None
        for _ in range(40):
            hwnd = window_of(game.process.pid)
            if hwnd:
                break
            time.sleep(0.5)
        if len(sys.argv) > 3:
            user32.SetWindowPos(ctypes.c_void_p(hwnd), None, 40, 40, int(sys.argv[2]), int(sys.argv[3]), 0x14)
            time.sleep(1.5)
        front(hwnd)
        left, top, w, h = gamewin.client_rect(hwnd)
        print(f"map {mapname}: area {a.p0.x},{a.p0.y}..{a.p1.x},{a.p1.y}; window {w}x{h} at {left},{top}")
        home = camera(game)
        samples = []
        for fy in [0.74 + 0.02 * k for k in range(13)]:
            for fx in [0.005 + 0.02 * k for k in range(16)]:
                px, py = int(w * fx), int(h * fy)
                if not gamewin.is_foreground(hwnd):
                    front(hwnd)
                mouse.tap(left + px, top + py)
                time.sleep(0.05)
                cam = camera(game)
                moved = abs(cam[0] - home[0]) > 0.5 or abs(cam[1] - home[1]) > 0.5
                if moved:
                    samples.append((px, py, cam[0], cam[1]))
                home = cam
        print(f"{len(samples)} spots moved the camera")
        if len(samples) < 6:
            return
        xs = [s[0] for s in samples]
        ys = [s[1] for s in samples]
        print(f"  minimap spots: x {min(xs)}..{max(xs)}, y {min(ys)}..{max(ys)} (pixels in the window)")
        # Fit camera = k * pixel + c, x and y apart, on spots away from the edges (the camera stops there).
        import numpy as np
        cx0, cx1 = np.percentile(xs, 25), np.percentile(xs, 75)
        cy0, cy1 = np.percentile(ys, 25), np.percentile(ys, 75)
        inner = [s for s in samples if cx0 <= s[0] <= cx1 and cy0 <= s[1] <= cy1] or samples
        kx, bx = np.polyfit([s[0] for s in inner], [s[2] for s in inner], 1)
        ky, by = np.polyfit([s[1] for s in inner], [s[3] for s in inner], 1)
        mid_x, mid_y = (a.p0.x + a.p1.x) / 2, (a.p0.y + a.p1.y) / 2
        px_mid, py_mid = (mid_x - bx) / kx, (mid_y - by) / ky
        side = max(a.p1.x - a.p0.x, a.p1.y - a.p0.y) / abs(kx)
        print(f"  {kx:.4f} world units per pixel across, {ky:.4f} down")
        print(f"  map middle at pixel {px_mid:.1f},{py_mid:.1f}; minimap side {side:.1f} px")
        print(f"  as shares of the height: middle x {px_mid / h:.4f}, middle y from the bottom "
              f"{(h - py_mid) / h:.4f}, side {side / h:.4f}")
        err = [abs(kx * s[0] + bx - s[2]) + abs(ky * s[1] + by - s[3]) for s in inner]
        print(f"  fit error on inner spots: mean {np.mean(err):.2f}, most {max(err):.2f}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
