"""OFFLINE: sizes of the small heap areas, and of those holding drawn things,
to see whether new drawn things can be looked for in fewer areas."""
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader as mr  # noqa: E402


def main():
    game = ps.start_game(steps=40)
    try:
        m = mr.GameMemory(game.process.pid)
        m.search(again=True)
        allsizes = collections.Counter(s for _, s in m._small_areas())
        actor = collections.Counter(m.areas.values())
        print("all areas:", sum(allsizes.values()), "MB", sum(k * v for k, v in allsizes.items()) / 1e6)
        for size, n in actor.most_common(12):
            print(f"size {size:#x}: {n} hold drawn things, of {allsizes[size]} areas this size")
        print("actor areas MB", sum(m.areas.values()) / 1e6)
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
