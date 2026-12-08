"""Check a fixed path found by ptrscan.py in a NEW offline game, and look at
the object it goes through: does it hold every unit's model entry?

    memwalk.py [exe offset] [o1] [o2]      default 0x5866ad8 0x1d8 0x40
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402

NAMES = {45: "SCV", 18: "CommandCenter", 341: "MineralField", 483: "MineralField750",
         880: "PurifierMineralField", 342: "VespeneGeyser"}


def q(handle, addr):
    b = mp.read(handle, addr, 8)
    return struct.unpack("<Q", b)[0] if len(b) == 8 else 0


def f3(handle, addr):
    b = mp.read(handle, addr, 12)
    return struct.unpack("<fff", b) if len(b) == 12 else None


def main():
    off, o1, o2 = (int(a, 0) for a in (sys.argv[1:4] if len(sys.argv) > 3 else ("0x5866ad8", "0x1d8", "0x40")))
    game = ps.start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        pos = {(round(u.pos.x, 2), round(u.pos.y, 2)): u for u in units}
        lo, _ = ps.module_range(game.process.pid)
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        a = q(h, lo + off)
        b = q(h, a + o1)
        entry = b + o2
        p = f3(h, entry)
        print(f"base {hex(lo)}  A={hex(a)}  B={hex(b)}  entry {hex(entry)} -> {p}")
        if p:
            u = pos.get((round(p[0], 2), round(p[1], 2)))
            print("  is", NAMES.get(u.unit_type, u.unit_type) if u else "no unit there")

        def unit_at(ptr):
            v = f3(h, ptr + o2)
            if not v:
                return None
            return pos.get((round(v[0], 2), round(v[1], 2)))

        span = int(os.environ.get("SPAN", "0x800"), 0)
        # A's own size: the slots run on while they hold model entries.
        direct = []
        for k in range(0, span, 8):
            u = unit_at(q(h, a + k))
            if u:
                direct.append((k, u))
        if direct:
            print(f"\nA holds {len(direct)} units directly, slots {hex(direct[0][0])}..{hex(direct[-1][0])}")
            seen = {u.tag for _, u in direct}
            mine = [u for u in units if u.alliance == raw_pb2.Self]
            print(f"  yours covered: {sum(u.tag in seen for u in mine)} of {len(mine)}; "
                  f"kinds {sorted({NAMES.get(u.unit_type, u.unit_type) for _, u in direct}, key=str)}")
            gaps = [direct[n + 1][0] - direct[n][0] for n in range(len(direct) - 1)]
            print(f"  slot gaps: {sorted(set(gaps))[:10]}")
        print(f"\nA: qwords that lead (+{hex(o2)}) to a unit, directly or as a list:")
        for k in range(0, min(span, 0x800), 8):
            v = q(h, a + k)
            if not 0x10000 < v < 0x7FFFFFFFFFFF:
                continue
            u = unit_at(v)
            if u:
                print(f"  A+{hex(k)} -> unit {NAMES.get(u.unit_type, u.unit_type)} owner {u.owner}")
                continue
            # a list: v points to an array of pointers?
            hits = []
            for j in range(0, 0x400, 8):
                w = q(h, v + j)
                if 0x10000 < w < 0x7FFFFFFFFFFF:
                    uu = unit_at(w)
                    if uu:
                        hits.append(NAMES.get(uu.unit_type, uu.unit_type))
            if len(hits) >= 2:
                print(f"  A+{hex(k)} -> array with {len(hits)} units: {hits[:12]}")
        print(f"\nunits in the game: {len(units)} "
              f"(yours {sum(u.alliance == raw_pb2.Self for u in units)})")
    finally:
        game.close()


if __name__ == "__main__":
    main()
