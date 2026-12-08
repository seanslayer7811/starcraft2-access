"""Measure spots in the StarCraft II window (for tuning menudata).

    python tools/spots.py GROUP [SCREEN]   brightness of each item in a menudata group
    python tools/spots.py x,y[,w,h] ...    spots in reference units (1456x819 frame)
    python tools/spots.py --save PATH      also save the picture as PNG
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import gamewin  # noqa: E402
import menudata  # noqa: E402


def main(args):
    save = None
    if "--save" in args:
        i = args.index("--save")
        save = args[i + 1]
        del args[i:i + 2]
    hwnd = gamewin.find_window()
    shot = gamewin.capture(hwnd) if hwnd else None
    if shot is None:
        print("no game picture")
        return
    rect, bgra = shot
    if save:
        from PIL import Image
        Image.fromarray(bgra[:, :, 2::-1]).save(save)
        print("saved", save)
    for arg in args:
        if "," in arg:
            parts = [float(p) for p in arg.split(",")]
            x, y = parts[:2]
            w, h = parts[2:4] if len(parts) >= 4 else (6, 6)
            v, rgb = gamewin.spot(bgra, x / menudata.REF_W, y / menudata.REF_H,
                                  w / menudata.REF_W, h / menudata.REF_H)
            print(f"{arg:20s} bright {v:6.1f}  rgb {tuple(round(c) for c in rgb)}")
        else:
            for item in menudata.all_items():
                if item.group == arg:
                    v = menudata.lit(bgra, item)
                    print(f"{item.label:28s} lit {v:6.1f}")


if __name__ == "__main__":
    main(sys.argv[1:])
