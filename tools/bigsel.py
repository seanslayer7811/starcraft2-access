"""A big selection: 30 Marines (debug-made) and the SCVs. OFFLINE, stepped.
How many wireframe buttons are shown (flags 0x21) and how many only have
their own flag (0x01), by kind; how long the search for the buttons takes."""
import os
import struct
import sys
import time
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from wireframes import box, selected  # noqa: E402
from wirebutton import buttons  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, debug_pb2  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402


def report(h, bs, label, n):
    own, shown = Counter(), Counter()
    for b in bs:
        f = mp.read(h, b + 0x48, 1)[0]
        kind = gstr(h, q(h, q(h, b + 0x230) + 0x20)) if f & 1 else None
        if f & 1:
            own[kind] += 1
        if f & 0x21 == 0x21:
            shown[kind] += 1
    print(f"{label} ({n} selected): shown {dict(shown)}; own flag {dict(own)}")


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=48, owner=1, pos=common_pb2.Point2D(x=cc.pos.x + 4, y=cc.pos.y - 4), quantity=30))]))
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        settle(game)
        t0 = time.time()
        bs = buttons(h, lo)
        print(f"{len(bs)} buttons found in {time.time() - t0:.1f} s")
        regions = sorted({next((b0, s) for b0, s, _ in mp.regions(h) if b0 <= b < b0 + s) for b in bs})
        print("in regions:", [(hex(b0), hex(s)) for b0, s in regions])
        select_at(game, cc.pos)
        settle(game)
        report(h, bs, "CC", len(selected(game)))
        box(game, 0, 0, 63, 63)
        settle(game)
        report(h, bs, "everything on the screen", len(selected(game)))
        box(game, 36, 36, 52, 52)
        settle(game)
        report(h, bs, "box on the Marines", Counter(selected(game)))
        box(game, 0, 0, 63, 63)
        settle(game)
        box(game, 0, 0, 34, 63)
        settle(game)
        report(h, bs, "left part", Counter(selected(game)))
        box(game, 0, 0, 63, 63)
        settle(game)
        report(h, bs, "everything again", Counter(selected(game)))
        obs, _ = game.request(observation=sc.RequestObservation())
        dead = [u.tag for u in obs.observation.raw_data.units if u.unit_type == 48][:25]
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(
            kill_unit=debug_pb2.DebugKillUnit(tag=dead))]))
        settle(game)
        report(h, bs, "25 Marines killed", len(selected(game)))
        marine = next(u for u in game.request(observation=sc.RequestObservation())[0].observation.raw_data.units
                      if u.unit_type == 48)
        select_at(game, marine.pos)
        settle(game)
        report(h, bs, "one Marine", len(selected(game)))
    finally:
        game.close()


if __name__ == "__main__":
    main()
