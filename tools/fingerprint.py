"""Save a reference picture of a dialog's title area, for menudata.DIALOGS.

    python tools/fingerprint.py NAME x,y,w,h     (reference units, 1456x819 frame)
    python tools/fingerprint.py --test           how well each saved one matches now

The reader compares the same spot of the live window with the saved
picture (a small grey thumbnail); nothing is read as text.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import numpy as np  # noqa: E402

import gamewin  # noqa: E402
import menudata  # noqa: E402


def main(args):
    hwnd = gamewin.find_window()
    shot = gamewin.capture(hwnd) if hwnd else None
    if shot is None:
        print("no game picture")
        return
    _, bgra = shot
    if args and args[0] == "--test":
        for dialog in menudata.DIALOGS:
            print(f"{dialog.name:20s} difference {menudata.fingerprint_difference(bgra, dialog):6.1f}")
        print("dimmed" if menudata.dimmed(bgra) else "not dimmed", f"(top bar {menudata.top_bar(bgra):.1f})")
        return
    name, box = args[0], [float(v) for v in args[1].split(",")]
    thumb = menudata.thumb(bgra, *box)
    os.makedirs(menudata.FINGERPRINTS, exist_ok=True)
    np.save(os.path.join(menudata.FINGERPRINTS, name + ".npy"), thumb)
    print("saved", name, box)


if __name__ == "__main__":
    main(sys.argv[1:])
