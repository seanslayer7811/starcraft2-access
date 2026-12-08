"""The command card's frames (type exe+0x2d82958): each one's name (+0x8 ->
+0x58), flags, and for the shown CommandButtonN frames the strings reachable
three pointer levels down. OFFLINE, stepped; the Command Center selected,
then an idle SCV."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from cardprobe import instances, strings_from  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, debug_pb2  # noqa: E402

FRAME = 0x2d82958


def name_of(h, f):
    return gstr(h, q(h, q(h, f + 8) + 0x58))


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
        frames = instances(h, lo + FRAME)
        print(len(frames), "frames;", sorted({name_of(h, f) for f in frames}, key=str)[:60])
        for label, u in (("CC", cc), ("SCV", scv)):
            print(f"\n=== {label} {select_at(game, u.pos)}")
            settle(game)
            for f in frames:
                n = gstr(h, q(h, q(h, f + 0x178) + 0x58)) or ""
                fl = mp.read(h, f + 0x48, 1)[0]
                if n.startswith("CommandButton") and fl & 0x21 == 0x21:
                    print(f"  {n} {hex(f)} flags {fl:#x}; parent {hex(q(h, f + 0x178))}")
                    if n in ("CommandButton0", "CommandButton1"):
                        for w, s in strings_from(h, q(h, f + 0x178), lo, hi, depth=3, span=0x800):
                            print("      ", w, repr(s))
    finally:
        game.close()


if __name__ == "__main__":
    main()
