"""Which byte of a command button says it can't be used yet? OFFLINE,
stepped. The CC selected: Upgrade to Orbital (button 3) is greyed out with
no Barracks; a Barracks is made (debug) and its frame read again. Bytes of
button 3 that changed, and are the same as in an usable button (0, Train
SCV) after, are printed; and the slot (+0x380..+0x480) separately."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from cardprobe import instances  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, debug_pb2  # noqa: E402

BUTTON = 0x2d83090
SPAN = 0x500


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        frames = {}
        for f in instances(h, lo + BUTTON):
            n = gstr(h, q(h, q(h, f + 8) + 0x58)) or ""
            if n.startswith("CommandButton"):
                frames[int(n[13:])] = f
        select_at(game, cc.pos)
        settle(game)
        before = {k: mp.read(h, f, SPAN) for k, f in frames.items()}
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=21, owner=1, pos=common_pb2.Point2D(x=cc.pos.x + 10, y=cc.pos.y + 10), quantity=1))]))
        settle(game)
        select_at(game, cc.pos)
        settle(game)
        after = {k: mp.read(h, f, SPAN) for k, f in frames.items()}
        b3, a3, a0, b0 = before[3], after[3], after[0], before[0]
        for i in range(SPAN):
            if b3[i] != a3[i]:
                print(f"  +{i:#x}: Orbital {b3[i]:#x} -> {a3[i]:#x}; Train SCV before {b0[i]:#x} after {a0[i]:#x};"
                      f" Planetary {before[4][i]:#x} -> {after[4][i]:#x}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
