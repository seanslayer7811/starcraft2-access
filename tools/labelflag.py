"""Which bytes say a panel label is shown? OFFLINE, Protoss, stepped. The
Nexus (energy shown) and a Probe (no energy: that label hidden, its old text
kept) are selected in turn; the 0xc0-byte objects around the health text
and the objects they point to are dumped, and bytes of the energy label (-1)
that differ between the two while those of the health label (0) do not are
printed.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from checkpaths import q, follow  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle, PATH  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402

os.environ["RACE"] = "Protoss"


def grab(h, holder):
    out = {}
    for k in (-4, -1, 0, 1):
        base = holder + k * 0xc0 - 0x60
        out[k] = mp.read(h, base, 0x180)
        # what its pointers lead to (the frame that owns the text?)
        for o in range(0, 0x180, 8):
            v = struct.unpack_from("<Q", out[k], o)[0]
            if 0x10000 < v < 0x7FFFFFFFFFFF and abs(v - base) > 0x1000:
                out[(k, o)] = mp.read(h, v, 0x200)
    return out


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, _ = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        hall = next(u for u in units if u.unit_type == 59)
        probe = next(u for u in units if u.unit_type == 84
                     and (u.pos.x - hall.pos.x) ** 2 + (u.pos.y - hall.pos.y) ** 2 > 12)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=hall.pos.x, y=hall.pos.y))))
        snaps = []
        for u in (hall, probe, hall, probe):
            select_at(game, u.pos)
            settle(game)
            snaps.append(grab(h, follow(h, lo, PATH)))
        nexus, prb, nexus2, prb2 = snaps

        def steady_change(key):
            a, b, c, d = (s.get(key, b"") for s in snaps)
            m = min(len(a), len(b), len(c), len(d))
            return [i for i in range(m) if a[i] == c[i] and b[i] == d[i] and a[i] != b[i]]

        for key in sorted(nexus, key=str):
            ch = steady_change(key)
            if ch:
                print(key, ", ".join(f"{i - (0x60 if isinstance(key, int) else 0):+#x}: "
                                     f"{nexus[key][i]}->{prb[key][i]}" for i in ch[:16]))
    finally:
        game.close()


if __name__ == "__main__":
    main()
