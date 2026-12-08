"""Which bit of a wireframe button follows the group? OFFLINE (REALTIME
recommended). 30 Marines made; several selections (one unit, everything, the
Marines, the SCVs, everything); for each byte offset and bit of the buttons
(0..0x400), the number of buttons with it set is compared with the number of
units the API says are selected (0 for one unit: the group panel is hidden).
Offsets that match in every state are printed, and how the kinds come out."""
import os
import sys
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

SPAN = 0x400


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
        bs = buttons(h, lo)
        states = []

        def record(label):
            settle(game)
            sel = selected(game)
            n = len(sel) if len(sel) > 1 else 0
            blobs = np.array([np.frombuffer(mp.read(h, b, SPAN).ljust(SPAN, b"\0"), dtype=np.uint8) for b in bs])
            kinds = [gstr(h, q(h, q(h, b + 0x230) + 0x20)) for b in bs]
            states.append((label, n, Counter(sel), blobs, kinds))
            print(label, n, Counter(sel))

        select_at(game, cc.pos)
        record("CC")
        box(game, 0, 0, 63, 63)
        record("everything")
        box(game, 36, 36, 52, 52)
        record("Marines")
        box(game, 0, 0, 34, 63)
        record("left part")
        box(game, 0, 0, 63, 63)
        record("everything again")
        marine = next(u for u in game.request(observation=sc.RequestObservation())[0].observation.raw_data.units
                      if u.unit_type == 48)
        select_at(game, marine.pos)
        record("one Marine")
        found = []
        for i in range(SPAN):
            for bit in range(8):
                m = 1 << bit
                if all(int(((s[3][:, i] & m) != 0).sum()) == s[1] for s in states):
                    found.append((i, m, False))
                if all(int(((s[3][:, i] & m) == 0).sum()) == s[1] for s in states):
                    found.append((i, m, True))
        print("matching bits:", [(hex(i), hex(m), "clear" if inv else "set") for i, m, inv in found])
        for i in range(SPAN):
            for bit in range(8):
                m = 1 << bit
                for inv in (False, True):
                    c = [int((((s[3][:, i] & m) == 0) if inv else ((s[3][:, i] & m) != 0)).sum()) for s in states]
                    if c[0] == c[5] == 0 and c[1] == c[4] and all(c[k] for k in (1, 2, 3, 4)) \
                            and len({c[1], c[2], c[3]}) == 3:
                        print(f"   near: {hex(i)}/{hex(m)} {'clear' if inv else 'set'}: {c}")
                        found.append((i, m, inv))
        for i, m, inv in found[:3]:
            for label, n, api, blobs, kinds in states:
                on = ((blobs[:, i] & m) == 0) if inv else ((blobs[:, i] & m) != 0)
                print(f"   {hex(i)}/{hex(m)} {label}: {Counter(k for k, o in zip(kinds, on) if o)} vs API {dict(api)}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
