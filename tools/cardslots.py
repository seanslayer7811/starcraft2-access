"""From a command card slot back to what holds the slots. OFFLINE, stepped,
the CC selected. Slots are objects S with S+0 -> button (id at +0x20), S+0x10
-> ability (id at +0x20), S+0xf0 -> unit (id at +0x20). The slot of the
"CommandCenterTrain" ability is found through its id string; what points to
the slots (reach 0x40) is printed with the neighbouring qwords and the
slots' small numbers (row, column?)."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr, chains_to  # noqa: E402
from uitext import find_text, pointers_to  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2  # noqa: E402


def idof(h, p):
    v = q(h, p)
    return gstr(h, q(h, v + 0x20)) if 0x10000 < v < 0x7FFFFFFFFFFF else None


def slot_words(h, s):
    return f"{idof(h, s)} / {idof(h, s + 0x10)} / {idof(h, s + 0xf0)}"


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        print("selected", select_at(game, cc.pos))
        settle(game)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        strs = find_text(blobs, "CommandCenterTrain")
        holders = [a for a, t, off in pointers_to(blobs, strs, 0x10)]
        abil = [a - 0x20 for a in holders]
        slots = []
        for a, t, off in pointers_to(blobs, abil, 0):
            s = a - 0x10
            if idof(h, s) and idof(h, s + 0xf0) == "CommandCenter":
                slots.append(s)
        print("slots of CommandCenterTrain:", [(hex(s), slot_words(h, s)) for s in slots])
        for s in slots:
            back = mp.read(h, s - 0x3000, 0x3000)
            starts = [(0x3000 - o, struct.unpack_from("<Q", back, o)[0] - lo) for o in range(0, len(back), 8)
                      if lo <= struct.unpack_from("<Q", back, o)[0] < hi]
            print("exe pointers before the slot (distance, exe offset):",
                  [(hex(d), hex(v)) for d, v in sorted(starts)[:20]])
            b = mp.read(h, s, 0x100)
            print(f"\nslot {hex(s)}: ints", [(hex(o), struct.unpack_from('<i', b, o)[0]) for o in range(0, 0x100, 4)
                                         if -2 < struct.unpack_from('<i', b, o)[0] < 40
                                         and struct.unpack_from('<i', b, o)[0] != 0])
            for a, t, off in pointers_to(blobs, [s], 0x40):
                if lo <= a < hi:
                    print(f"   held in the game program +{a - lo:#x}")
                    continue
                print(f"   held at {hex(a)} (+{off:#x}); neighbours:")
                for k in range(-16, 17):
                    v = q(h, a + k * 8)
                    w = slot_words(h, v - off) if 0x10000 < v < 0x7FFFFFFFFFFF else None
                    if w and "None / None" not in w:
                        print(f"      [{k:+d}] {hex(v)} {w}")
        if slots:
            print("\nchains to the first slot's holder:")
            first = [a for a, t, off in pointers_to(blobs, [slots[0]], 0x40) if not lo <= a < hi]
            if first:
                for off, chain in sorted(chains_to(blobs, first[0], lo, hi, 4, 0x400), key=lambda f: len(f[1]))[:10]:
                    print("  SC2_x64.exe+" + hex(off) + "".join(f" -> +{hex(o)}" for o in chain))
    finally:
        game.close()


if __name__ == "__main__":
    main()
