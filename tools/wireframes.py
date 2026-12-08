"""Find the group panel's wireframe buttons: interface frames of one kind
(same first qword, a vtable in the game program) whose shown count (+0x48
flags & 0x21 == 0x21) follows the number of units selected. OFFLINE, stepped.
States: the CC alone, all SCVs on the screen, part of them, one SCV.
"""
import os
import sys
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402


def counts(h, lo, hi):
    shown, total = Counter(), Counter()
    for base, size, _ in mp.regions(h):
        data = mp.read(h, base, size)
        if not data or len(data) < 0x50:
            continue
        a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
        idx = np.nonzero((a >= lo) & (a < hi))[0]
        idx = idx[idx * 8 + 0x48 < len(data)]
        if not len(idx):
            continue
        b = np.frombuffer(data, dtype=np.uint8)
        fl = b[idx * 8 + 0x48]
        vt = a[idx]
        on = (fl & 0x21) == 0x21
        for v, n in zip(*np.unique(vt[on], return_counts=True)):
            shown[int(v)] += int(n)
        for v, n in zip(*np.unique(vt, return_counts=True)):
            total[int(v)] += int(n)
    return shown, total


def box(game, x0, y0, x1, y1):
    r = spatial_pb2.ActionSpatialUnitSelectionRect(selection_add=False)
    c = r.selection_screen_coord.add()
    c.p0.x, c.p0.y, c.p1.x, c.p1.y = x0, y0, x1, y1
    act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_rect=r))


def selected(game):
    obs, _ = game.request(observation=sc.RequestObservation())
    return [u.unit_type for u in obs.observation.raw_data.units if u.is_selected]


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        scv = next(u for u in units if u.unit_type == 45 and (u.pos.x - cc.pos.x) ** 2 + (u.pos.y - cc.pos.y) ** 2 > 12)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        states = []
        select_at(game, cc.pos)
        settle(game)
        states.append(("CC", len(selected(game)), counts(h, lo, hi)))
        box(game, 0, 0, 63, 63)
        settle(game)
        states.append(("all SCVs", len(selected(game)), counts(h, lo, hi)))
        for x1 in (32, 40, 24):
            box(game, 0, 0, x1, 63)
            settle(game)
            n = len(selected(game))
            if 1 < n < states[1][1]:
                states.append((f"box to {x1}", n, counts(h, lo, hi)))
                break
        select_at(game, scv.pos)
        settle(game)
        states.append(("one SCV", len(selected(game)), counts(h, lo, hi)))
        print([(name, n) for name, n, _ in states])
        vts = set()
        for _, _, (shown, _) in states:
            vts |= set(shown)
        for v in vts:
            row = [s[2][0][v] for s in states]
            ns = [s[1] if s[1] > 1 else 0 for s in states]
            d = [r - n for r, n in zip(row, ns)]
            if len(set(d)) == 1 or (len(set(row)) > 1 and len(set(d)) <= 2):
                print(f"  exe+{v - lo:#x}: shown {row}, selected {[s[1] for s in states]}, "
                      f"in all {[s[2][1][v] for s in states]}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
