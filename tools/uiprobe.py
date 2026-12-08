"""The numbers the game shows at the top (minerals, gas, supply) as text in
memory. OFFLINE game: the debug command gives 5000 minerals and gas, then
the texts "5050", "5000" and "12/15" (or whatever the API says) are searched
as UTF-8 and UTF-16, and what surrounds them printed.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2  # noqa: E402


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
        print("API:", texts)
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        for t in texts:
            for enc in ("utf-8", "utf-16-le"):
                raw = t.encode(enc)
                # whole number: not part of a longer number
                pat = re.compile(rb"(?<![0-9])" + re.escape(raw) + rb"(?![0-9])" if enc == "utf-8"
                                 else re.escape(raw))
                found = []
                for base, data, kind in blobs:
                    for m in pat.finditer(data):
                        found.append((base + m.start(), data[max(0, m.start() - 24):m.end() + 24]))
                        if len(found) >= 400:
                            break
                print(f"\n'{t}' {enc}: {len(found)} places")
                for a, ctx in found[:8]:
                    shown = ctx.decode(enc, "replace") if enc == "utf-16-le" else ctx
                    print(f"  {hex(a)}: {shown!r}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
