"""Where are the camera's x, y and the game clock (loop count) in memory?
OFFLINE game. The camera is moved to three places and the clock stepped;
the addresses that follow along every time are kept, and fixed paths from
SC2_x64.exe to them looked for in two maps (LEVELS, REACH as uicommon).

    camprobe.py         both, two maps; good paths to campath_good.txt
"""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uicommon import all_chains  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def snapshot(h):
    blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
    return [b for b in blobs if b[1]]


def float_pairs(blobs, x, y, tol=0.05):
    out = set()
    for base, data, _ in blobs:
        n = len(data) // 4
        if n < 2:
            continue
        f = np.frombuffer(data, dtype="<f4", count=n)
        with np.errstate(invalid="ignore"):
            hit = np.nonzero(np.abs(f[:-1] - x) < tol)[0]
            hit = hit[np.abs(f[hit + 1] - y) < tol]
        out.update(base + int(k) * 4 for k in hit)
    return out


def u32s(blobs, value):
    out = set()
    for base, data, _ in blobs:
        a = np.frombuffer(data, dtype="<u4", count=len(data) // 4)
        out.update(base + int(k) * 4 for k in np.nonzero(a == value)[0])
    return out


def move(game, x, y):
    game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
        camera_move=raw_pb2.ActionRawCameraMove(center_world_space=common_pb2.Point(x=x, y=y))))]))
    game.request(step=sc.RequestStep(count=3))
    obs, _ = game.request(observation=sc.RequestObservation())
    c = obs.observation.raw_data.player.camera
    return c.x, c.y, obs.observation.game_loop


def one_game(mapname):
    game = ps.start_game(mapname=mapname)
    try:
        info, _ = game.request(game_info=sc.RequestGameInfo())
        a = info.start_raw.playable_area
        spots = [((a.p0.x * 3 + a.p1.x) / 4, (a.p0.y * 3 + a.p1.y) / 4),
                 ((a.p0.x + a.p1.x * 3) / 4, (a.p0.y + a.p1.y) / 2),
                 ((a.p0.x + a.p1.x) / 2, (a.p0.y + a.p1.y * 3) / 4)]
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        cam = loop = None
        for n, (x, y) in enumerate(spots):
            cx, cy, gl = move(game, x, y)
            game.request(step=sc.RequestStep(count=7 * (n + 1)))
            obs, _ = game.request(observation=sc.RequestObservation())
            gl = obs.observation.game_loop
            blobs = snapshot(h)
            c, l = float_pairs(blobs, cx, cy), u32s(blobs, gl)
            cam = c if cam is None else cam & c
            loop = l if loop is None else loop & l
            print(f"  {mapname} camera {cx:.2f},{cy:.2f}: {len(cam)} places; loop {gl}: {len(loop)} places")
        heap_cam = sorted(a for a in cam if not lo <= a < hi)
        heap_loop = sorted(a for a in loop if not lo <= a < hi)
        print("  camera in the program itself:", [hex(a - lo) for a in cam if lo <= a < hi])
        print("  loop in the program itself:", [hex(a - lo) for a in loop if lo <= a < hi])
        result = {}
        for name, places in (("camera", heap_cam[:6]), ("loop", heap_loop[:6])):
            if os.environ.get("ONLY", name) != name:
                result[name] = set()
                continue
            print(f"  {name} places: {[hex(p) for p in places]}")
            chains = set()
            for p in places:
                chains |= {(name,) + c for c in all_chains(blobs, p, lo, hi)}
            # also the places inside the program (a level-0 path)
            chains |= {(name, a - lo) for a in (cam if name == "camera" else loop) if lo <= a < hi}
            result[name] = chains
        return result
    finally:
        game.close()


def main():
    a = one_game("10000 Feet")
    b = one_game("Ashen Cradle")
    lines = []
    for name in ("camera", "loop"):
        both = sorted(a[name] & b[name], key=len)
        print(f"\n{name}: {len(both)} paths in both games")
        for c in both[:10]:
            print("  SC2_x64.exe+" + hex(c[1]) + "".join(f" -> +{hex(o)}" for o in c[2:]))
        lines += [name + " " + " ".join(hex(x) for x in c[1:]) for c in both]
    with open(os.path.join(HERE, "campath_good.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
