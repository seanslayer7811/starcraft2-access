"""The one-unit panel's labels, every 0xc0 around the health label, for the
town hall and a worker of the race in RACE (OFFLINE, stepped)."""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q, follow  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle, PATH  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402

HALLS = {18, 59, 86}
WORKERS = {45, 84, 104}


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, _ = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        hall = next(u for u in units if u.unit_type in HALLS)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=hall.pos.x, y=hall.pos.y))))
        others = [u for u in units if u.alliance == 1 and u.unit_type not in HALLS
                  and (u.pos.x - hall.pos.x) ** 2 + (u.pos.y - hall.pos.y) ** 2 > 12]
        from s2clientprotocol import debug_pb2
        w = others[0]
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(unit_value=debug_pb2.DebugSetUnitValue(unit_value=debug_pb2.DebugSetUnitValue.Life, value=15, unit_tag=w.tag)),
            debug_pb2.DebugCommand(unit_value=debug_pb2.DebugSetUnitValue(unit_value=debug_pb2.DebugSetUnitValue.Shields, value=7, unit_tag=w.tag))]))
        settle(game)
        for u in [hall, w]:
            print(f"\n{u.unit_type}: hp {u.health}/{u.health_max} shields {u.shield}/{u.shield_max} "
                  f"energy {u.energy}/{u.energy_max}; selected {select_at(game, u.pos)}")
            settle(game)
            holder = follow(h, lo, PATH)
            frame = follow(h, lo, PATH[:3]) and q(h, follow(h, lo, PATH[:3]))
            print("   frame flags", hex(mp.read(h, frame + 0x48, 1)[0]) if frame else None)
            for k in range(-12, 12):
                v = q(h, holder + k * 0xc0)
                s = gstr(h, v) if 0x10000 < v < 0x7FFFFFFFFFFF else None
                if s is not None:
                    lab = holder + k * 0xc0 - 0x28
                    print(f"   {k:+d}: {s!r}  flags {mp.read(h, lab + 0x48, 1)[0]:#x}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
