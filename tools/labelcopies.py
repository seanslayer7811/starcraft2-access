"""OFFLINE: the copies of the top bar's labels (ResourceLabel0.., SupplyLabel):
their flags, text and parent, to tell the one shown from the other."""
import os
import struct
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
        for name in mr.BAR_NAMES:
            for f in m.frames.get(name, {}):
                b = m.read(f, 0x200)
                t = struct.unpack_from("<Q", b, 0x1d8)[0]
                text = m.text(m.q(t + 0x28)) if mr._ok(t) else None
                text2 = m.text(m.q(t + 0x28 - 0x28)) if mr._ok(t) else None
                print(name, hex(f), "flags", b[0x48:0x50].hex(), "text", repr(text), repr(text2),
                      "t", hex(t), "+0x10..0x40", b[0x10:0x40].hex())
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
