"""Find the command card's buttons: interface frames of one kind whose shown
count (+0x48 flags & 0x21 == 0x21) differs between the Command Center and an
SCV selected (a few buttons each). For those kinds, the strings reachable
from a shown one (two pointer levels) are printed. OFFLINE (REALTIME
recommended)."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from wireframes import counts  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402
import numpy as np  # noqa: E402


def instances(h, vt):
    out = []
    for base, size, _ in mp.regions(h):
        data = mp.read(h, base, size)
        if not data:
            continue
        a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
        out += [base + int(k) * 8 for k in np.nonzero(a == vt)[0]]
    return out


def strings_from(h, p, lo, hi, depth=2, span=0x400, seen=None):
    seen = set() if seen is None else seen
    found = []
    blob = mp.read(h, p, span)
    for o in range(0, len(blob) - 7, 8):
        v = struct.unpack_from("<Q", blob, o)[0]
        if not 0x10000 < v < 0x7FFFFFFFFFFF or lo <= v < hi or v in seen:
            continue
        seen.add(v)
        s = gstr(h, v)
        if s:
            found.append((f"+{o:#x}", s[:60]))
        elif depth > 1:
            found += [(f"+{o:#x}{w}", s2) for w, s2 in strings_from(h, v, lo, hi, depth - 1, 0x100, seen)]
    return found


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        from s2clientprotocol import debug_pb2
        mid = (sum(u.pos.x for u in units if u.unit_type == 45) / 12, sum(u.pos.y for u in units if u.unit_type == 45) / 12)
        spot = common_pb2.Point2D(x=2 * cc.pos.x - mid[0], y=2 * cc.pos.y - mid[1])   # behind the CC: idle
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=45, owner=1, pos=spot, quantity=1))]))
        game.request(step=sc.RequestStep(count=4))
        obs, _ = game.request(observation=sc.RequestObservation())
        scv = min((u for u in obs.observation.raw_data.units if u.unit_type == 45),
                  key=lambda u: (u.pos.x - spot.x) ** 2 + (u.pos.y - spot.y) ** 2)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        states = []
        for label, u in (("CC", cc), ("SCV", scv), ("CC again", cc)):
            print(label, select_at(game, u.pos))
            settle(game)
            states.append(counts(h, lo, hi)[0])
        cand = [v for v in set(states[0]) | set(states[1])
                if states[0][v] == states[2][v] and states[0][v] != states[1][v]
                and 2 <= states[0][v] <= 20 and 2 <= states[1][v] <= 20]
        for v in cand:
            print(f"exe+{v - lo:#x}: CC {states[0][v]}, SCV {states[1][v]}")
        select_at(game, cc.pos)
        settle(game)
        for v in cand[:6]:
            shown = [b for b in instances(h, v) if mp.read(h, b + 0x48, 1)[0] & 0x21 == 0x21]
            print(f"\nexe+{v - lo:#x}: {len(shown)} shown with the CC")
            for b in shown[:3]:
                print("  ", hex(b), strings_from(h, b, lo, hi)[:30])
    finally:
        game.close()


if __name__ == "__main__":
    main()
