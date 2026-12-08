"""Where are the command buttons on the screen? OFFLINE, stepped, window
size from argv (w h). The CommandButton frames' floats and ints are compared:
offsets where button 01 - 00 == 02 - 01 (a step across) and 05 - 00 is a
step down are printed with their values, next to the window size."""
import ctypes
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import gamewin  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from cardprobe import instances  # noqa: E402
from minimapcal import window_of  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402

BUTTON = 0x2d83090
SPAN = 0x380


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        hwnd = window_of(game.process.pid)
        if len(sys.argv) > 2:
            ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(hwnd), None, 40, 40, int(sys.argv[1]),
                                              int(sys.argv[2]), 0x14)
            time.sleep(1.5)
        left, top, w, hgt = gamewin.client_rect(hwnd)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        select_at(game, cc.pos)
        settle(game)
        by = {}
        for f in instances(h, lo + BUTTON):
            n = gstr(h, q(h, q(h, f + 8) + 0x58)) or ""
            if n.startswith("CommandButton"):
                by[int(n[13:])] = mp.read(h, f, SPAN)
        print(f"window {w}x{hgt}; buttons {sorted(by)}")
        b0, b1, b2, b5, b14 = by[0], by[1], by[2], by[5], by[14]
        for o in range(0, SPAN - 3, 4):
            for fmt in ("<f", "<i"):
                v = [struct.unpack_from(fmt, b, o)[0] for b in (b0, b1, b2, b5, b14)]
                if fmt == "<f" and not all(abs(x) < 1e6 for x in v):
                    continue
                d1, d2, d5 = v[1] - v[0], v[2] - v[1], v[3] - v[0]
                if (abs(d1 - d2) < 1e-3 and abs(d1) > 1e-3) or (abs(d5) > 1e-3 and abs(d1) < 1e-3):
                    print(f"  +{o:#x} {fmt}: 00 {v[0]:.4g}, 01 {v[1]:.4g}, 02 {v[2]:.4g}, 05 {v[3]:.4g}, 14 {v[4]:.4g}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
