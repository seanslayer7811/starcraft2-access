"""The panel's label frames: which qwords of the panel object (the step before
the health label's frame) point to frames whose text object is one of the
labels around the health text, and each frame's flags (+0x48; 0x20 = shown)
with the Nexus, then a Probe, selected. OFFLINE, Protoss, stepped.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q, follow  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle, PATH  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

os.environ.setdefault("RACE", "Protoss")
HALL = {"Protoss": 59, "Terran": 18, "Zerg": 86}
WORKER = {"Protoss": 84, "Terran": 45, "Zerg": 104}


def frames(h, lo):
    panel = q(h, follow(h, lo, PATH[:2]))          # step2
    holder = follow(h, lo, PATH)
    out = []
    blob = mp.read(h, panel, 0x800)
    for o in range(0, len(blob), 8):
        f = struct.unpack_from("<Q", blob, o)[0]
        if not 0x10000 < f < 0x7FFFFFFFFFFF:
            continue
        t = q(h, f + 0x1d8)
        if not t:
            continue
        d = t + 0x28 - holder
        if d % 0xc0 == 0 and abs(d) <= 12 * 0xc0:
            out.append((o, d // 0xc0, f))
    return panel, out


def main():
    race = os.environ["RACE"]
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, _ = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        hall = next(u for u in units if u.unit_type == HALL[race])
        worker = next(u for u in units if u.unit_type == WORKER[race]
                      and (u.pos.x - hall.pos.x) ** 2 + (u.pos.y - hall.pos.y) ** 2 > 12)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=hall.pos.x, y=hall.pos.y))))
        for u in (hall, worker):
            print("selected", select_at(game, u.pos))
            settle(game)
            panel, fr = frames(h, lo)
            holder = follow(h, lo, PATH)
            for o, k, f in fr:
                flags = mp.read(h, f + 0x48, 1)[0]
                print(f"   panel+{o:#x} -> frame {f:#x}: label {k:+d} {gstr(h, q(h, holder + k * 0xc0))!r} "
                      f"flags {flags:#x}{' shown' if flags & 0x20 else ''}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
