"""OFFLINE: what the top bar's text objects belong to, so they can be found by
name (like the command card) instead of by static paths, which did not hold
in a game that went through the menus. Also times the reader's parts.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import numpy as np  # noqa: E402
import ptrscan as ps  # noqa: E402
import memreader as mr  # noqa: E402


def timed(name, f, n=3):
    t = time.perf_counter()
    for _ in range(n):
        r = f()
    print(f"{name}: {(time.perf_counter() - t) / n * 1000:.1f} ms")
    return r


def main():
    game = ps.start_game(steps=40)
    try:
        m = mr.GameMemory(game.process.pid)
        timed("search again", lambda: m.search(again=True), 1)
        timed("search new", lambda: m.search(), 1)
        print("areas", len(m.areas), "MB", sum(m.areas.values()) / 1e6, "card frames", len(m.card_frames))
        timed("things", m.things)
        timed("top_bar", m.top_bar)
        timed("selection", m.selection)
        timed("card", m.card)
        timed("small areas", m._small_areas)
        timed("search sweep x8", lambda: [m.search() for _ in range(8)], 1)
        print("top bar", m.top_bar(), "path", m.ui_path, "frames", {n: len(v) for n, v in m.frames.items()})
        print("card", m.card())
        if m.ui_path is None:
            m.close()
            return
        a = m.follow(m.ui_path)
        objs = [a + k * 0xc0 - 0x28 for k in range(5)]
        print("text objects", [hex(o) for o in objs])
        # who points at them
        targets = {o: k for k, o in enumerate(objs)}
        for base, size in m._small_areas():
            data = m.read(base, size)
            if not data:
                continue
            arr = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            for o, k in targets.items():
                for i in np.nonzero(arr == o)[0]:
                    p = base + int(i) * 8
                    for off in (0x1d8, 0x110, 0x48, 0x30):
                        f = p - off
                        vt = m.q(f)
                        name = m.text(m.q(m.q(f + 8) + 0x58)) if mr._ok(m.q(f + 8)) else None
                        if name and m.lo <= vt < m.hi:
                            print(f"label {k}: frame {hex(f)} (+{hex(off)}) type exe+{hex(vt - m.lo)} name {name!r}")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
