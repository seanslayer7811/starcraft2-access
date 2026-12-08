"""What points to the top bar's text ("5050" minerals, "12/15" supply)?
OFFLINE game. For each text's string object, the qwords pointing at it (and
two more levels up) are found, and the text strings near each one printed:
the interface frame that shows it, and that frame's name.
"""
import os
import re
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2  # noqa: E402

GSTR = re.compile(rb"[\x05-\xff]\x00\x00\x00\x81\x00\x00\x00([\x20-\x7e]{2,80})\x00")


def strings_near(h, addr, span=0x200):
    """Game strings reachable from the pointers in addr-span..addr+span."""
    out = []
    blob = mp.read(h, addr - span, 2 * span)
    for o in range(0, len(blob) - 7, 8):
        p = struct.unpack_from("<Q", blob, o)[0]
        if 0x10000 < p < 0x7FFFFFFFFFFF:
            s = mp.read(h, p, 0x60)
            m = GSTR.match(s[0x10:]) or GSTR.match(s)
            if m:
                out.append((o - span, m.group(1).decode()))
    return out


def find_text(blobs, text):
    pat = re.compile(rb"[\x05-\xff]\x00\x00\x00\x81\x00\x00\x00" + re.escape(text.encode()) + rb"\x00")
    found = []
    for base, data, _ in blobs:
        for m in pat.finditer(data):
            found.append(base + m.start() - 0x10)     # the object: 16 bytes before the length
    return found


def pointers_to(blobs, targets, reach=0x20):
    t = np.array(sorted(targets), dtype=np.uint64)
    out = []
    for base, data, _ in blobs:
        arr = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
        idx = np.searchsorted(t, arr, side="left")
        ok = idx < len(t)
        idx2 = np.where(ok, idx, 0)
        diff = t[idx2] - arr
        for k in np.nonzero(ok & (diff <= reach) & (arr > 0x10000))[0][:2000]:
            out.append((base + int(k) * 8, int(t[idx2[k]]), int(diff[k])))
    return out


def main():
    game = ps.start_game()
    try:
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(game_state=debug_pb2.minerals),
            debug_pb2.DebugCommand(game_state=debug_pb2.gas)]))
        game.request(step=sc.RequestStep(count=8))
        obs, _ = game.request(observation=sc.RequestObservation())
        pc = obs.observation.player_common
        texts = [str(pc.minerals), str(pc.vespene), f"{pc.food_used}/{pc.food_cap}"]
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        for t in texts:
            objs = find_text(blobs, t)
            print(f"\n'{t}': string objects {[hex(o) for o in objs]}")
            level = [(o, []) for o in objs]
            for depth in range(1, 4):
                ptrs = pointers_to(blobs, [a for a, _ in level], 0x20 if depth == 1 else 0x400)
                chains = dict(level)
                level = []
                for addr, target, off in ptrs:
                    chain = [off] + chains[target]
                    level.append((addr, chain))
                    names = [s for _, s in strings_near(h, addr)][:6]
                    where = f"exe+{addr - lo:#x}" if lo <= addr < hi else hex(addr)
                    if depth == 1 or names:
                        print(f"  {'  ' * depth}{where} (chain {[hex(c) for c in chain]}): {names}")
                if len(level) > 60:
                    print(f"  {len(level)} at depth {depth}; stopping")
                    break
    finally:
        game.close()


if __name__ == "__main__":
    main()
