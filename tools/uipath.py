"""A fixed path from SC2_x64.exe to the top bar's resource labels. OFFLINE
game. The minerals text "5050" (after the debug command) is found, the
holder pointing at it (+8 into the string object), the five holders 0xc0
apart (minerals, gas, two custom resources, supply) printed, and pointer
chains searched from the holder table back to the game program.

    uipath.py [levels] [reach]
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uitext import find_text, pointers_to  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2  # noqa: E402


def gstr(h, p):
    """The text of a game string object: length*4+1 at +0x18, 0x81 at +0x1c, text at +0x20."""
    b = mp.read(h, p, 0x80)
    if len(b) < 0x24 or b[0x1c:0x20] != b"\x81\0\0\0":
        return None
    n = (struct.unpack_from("<I", b, 0x18)[0] - 1) // 4
    return b[0x20:0x20 + n].decode("utf-8", "replace")


def chains_to(blobs, target, lo, hi, levels, reach):
    chains, frontier, found = {target: []}, {target}, []
    for level in range(1, levels + 1):
        ptrs = ps.pointers_to(blobs, frontier, reach)
        frontier = set()
        for addr, (t, off) in ptrs.items():
            if addr in chains:
                continue
            chains[addr] = [off] + chains[t]
            if lo <= addr < hi:
                found.append((addr - lo, chains[addr]))
            else:
                frontier.add(addr)
        print(f"  level {level}: {len(ptrs)} pointers, {len(found)} from the game program")
        if (found and not os.environ.get("ALL")) or len(frontier) > 200000:
            break
    return found


def main():
    levels = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    reach = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x400
    game = ps.start_game()
    try:
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(game_state=debug_pb2.minerals)]))
        game.request(step=sc.RequestStep(count=8))
        obs, _ = game.request(observation=sc.RequestObservation())
        minerals = str(obs.observation.player_common.minerals)
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        obj = find_text(blobs, minerals)[0]
        holder = next(a for a, t, off in pointers_to(blobs, [obj - 8], 0) if not lo <= a < hi
                      and a < 0x7FF000000000)
        print("minerals text:", gstr(h, obj - 8))
        print(f"minerals holder {hex(holder)}")
        for k in range(-2, 7):
            p = struct.unpack("<Q", mp.read(h, holder + k * 0xc0, 8))[0]
            print(f"  holder {k:+d}: {gstr(h, p) if 0x10000 < p < 0x7FFFFFFFFFFF else None!r}")
        found = chains_to(blobs, holder, lo, hi, levels, reach)
        for off, chain in sorted(found, key=lambda f: len(f[1]))[:20]:
            print("  SC2_x64.exe+" + hex(off) + "".join(f" -> +{hex(o)}" for o in chain))
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "uipath.txt"), "w") as f:
            for off, chain in found:
                f.write(hex(off) + " " + " ".join(hex(o) for o in chain) + "\n")
    finally:
        game.close()


if __name__ == "__main__":
    main()
