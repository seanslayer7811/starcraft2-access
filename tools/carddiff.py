"""Where does the command card say which buttons it shows? OFFLINE, stepped.
Memory is read with the CC selected, an idle SCV, then the CC again. Qwords
that are the same both CC times and different with the SCV, and point (both
times) to objects holding a game string at +0x10..+0x40, are printed with
those strings, grouped by region: the card's slots should show as a run of
entries "SCV" / "Move", "Rally" / "Stop" and so on."""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, debug_pb2  # noqa: E402


def snapshot(h):
    return {(b, s): mp.read(h, b, s) for b, s, _ in mp.regions(h) if s <= 64 << 20}


def label(h, v, cache):
    if v in cache:
        return cache[v]
    out = None
    blob = mp.read(h, v, 0x48)
    for o in range(0x10, 0x48, 8):
        if o + 8 > len(blob):
            break
        p = struct.unpack_from("<Q", blob, o)[0]
        if 0x10000 < p < 0x7FFFFFFFFFFF:
            s = gstr(h, p)
            if s and s.isprintable() and len(s) < 60:
                out = f"+{o:#x}:{s}"
                break
    cache[v] = out
    return out


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        mid = (sum(u.pos.x for u in units if u.unit_type == 45) / 12, sum(u.pos.y for u in units if u.unit_type == 45) / 12)
        spot = common_pb2.Point2D(x=2 * cc.pos.x - mid[0], y=2 * cc.pos.y - mid[1])
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=45, owner=1, pos=spot, quantity=1))]))
        game.request(step=sc.RequestStep(count=4))
        obs, _ = game.request(observation=sc.RequestObservation())
        scv = min((u for u in obs.observation.raw_data.units if u.unit_type == 45),
                  key=lambda u: (u.pos.x - spot.x) ** 2 + (u.pos.y - spot.y) ** 2)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        snaps = []
        for u in (cc, scv, cc):
            print("selected", select_at(game, u.pos))
            settle(game)
            snaps.append(snapshot(h))
        cache = {}
        hits = []
        for key, a in snaps[0].items():
            b, c = snaps[1].get(key), snaps[2].get(key)
            if not b or not c or not (len(a) == len(b) == len(c)):
                continue
            n = len(a) // 8
            A = np.frombuffer(a, "<u8", n)
            B = np.frombuffer(b, "<u8", n)
            C = np.frombuffer(c, "<u8", n)
            idx = np.nonzero((A == C) & (A != B) & (A > 0x10000) & (A < 0x7FFFFFFFFFFF)
                             & (B > 0x10000) & (B < 0x7FFFFFFFFFFF))[0]
            for k in idx[:20000]:
                va, vb = int(A[k]), int(B[k])
                if lo <= va < hi:
                    continue
                la, lb = label(h, va, cache), label(h, vb, cache)
                if la and lb and la != lb:
                    hits.append((key[0] + int(k) * 8, la, lb))
        hits.sort()
        print(len(hits), "qwords")
        last = 0
        for addr, la, lb in hits[:300]:
            gap = addr - last
            last = addr
            print(f"  {addr:#x} (+{gap:#x}): CC {la!r}  SCV {lb!r}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
