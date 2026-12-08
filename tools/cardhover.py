"""Map the command buttons' rectangles (frame +0xa8 top, +0xac left, +0xb0
bottom, +0xb4 right, in interface units) to window pixels. OFFLINE, REALTIME,
the game's window comes to the front and the mouse moves over it (no clicks).
The CC is selected; for each mouse spot the frame whose bytes change from
the mouse-away state is the hovered button. A straight fit, pixels = a * unit
+ b for x and y, is printed with the share of the height.

    cardhover.py [w h]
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
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from cardprobe import instances  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402

BUTTON = 0x2d83090
user32 = ctypes.windll.user32


def rect(h, f):
    return struct.unpack("<ffff", mp.read(h, f + 0xa8, 16))   # top, left, bottom, right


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
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        time.sleep(0.5)
        for _ in range(5):
            select_at(game, cc.pos)
            time.sleep(1)
            obs, _ = game.request(observation=sc.RequestObservation())
            sel = [u.unit_type for u in obs.observation.raw_data.units if u.is_selected]
            if sel == [18]:
                break
        print("selected", sel)
        frames = {}
        for f in instances(h, lo + BUTTON):
            n = gstr(h, q(h, q(h, f + 8) + 0x58)) or ""
            if n.startswith("CommandButton"):
                frames[int(n[13:])] = f
        rects = {k: rect(h, f) for k, f in frames.items()}
        print(f"window {w}x{hgt} at {left},{top}; button 0 {rects[0]}, 14 {rects[14]}")
        user32.SetCursorPos(left + w // 2, top + hgt // 3)
        time.sleep(0.4)
        base = {k: mp.read(h, f, 0x800) for k, f in frames.items()}
        samples = []
        for fy in np.arange(0.70, 1.0, 0.02):
            for fx in np.arange(0.55, 1.0, 0.015):
                if not gamewin.is_foreground(hwnd):
                    front(hwnd)
                px, py = int(left + fx * w), int(top + fy * hgt)
                user32.SetCursorPos(px, py)
                time.sleep(0.12)
                hit = []
                for k, f in frames.items():
                    now = mp.read(h, f, 0x800)
                    if now != base[k]:
                        hit.append(k)
                if hit and len(samples) < 3 and fy > 0.9:
                    print('   spot', fx, fy, 'changed', hit)
                if len(hit) == 1:
                    samples.append((px - left, py - top, hit[0]))
        user32.SetCursorPos(left + w // 2, top + hgt // 3)
        print(f"{len(samples)} spots over one button")
        if len(samples) < 6:
            return
        # each button's pixel middle, against its rectangle's middle in units
        ux, uy, pxs, pys = [], [], [], []
        for k in sorted({s[2] for s in samples}):
            pts = [s for s in samples if s[2] == k]
            t, l, b, r = rects[k]
            ux.append((l + r) / 2)
            uy.append((t + b) / 2)
            pxs.append(np.mean([s[0] for s in pts]))
            pys.append(np.mean([s[1] for s in pts]))
            print(f"  button {k:2d}: {len(pts)} spots, pixel middle {pxs[-1]:.0f},{pys[-1]:.0f}; units {ux[-1]:.0f},{uy[-1]:.0f}")
        ax, bx = np.polyfit(ux, pxs, 1)
        ay, by = np.polyfit(uy, pys, 1)
        print(f"x pixels = {ax:.5f} * units + {bx:.1f};  y pixels = {ay:.5f} * units + {by:.1f}")
        print(f"as shares of the height: scale {ax / hgt:.6f} / {ay / hgt:.6f}; x offset from the right edge "
              f"{(bx - w) / hgt:.4f}, from the middle {(bx - w / 2) / hgt:.4f}, from the left {bx / hgt:.4f}; "
              f"y offset {by / hgt:.4f}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
