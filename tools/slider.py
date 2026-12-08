"""Find a slider knob in the game window (for tuning menudata).

    python tools/slider.py y x0 x1 [above]   knob position as a share of x0..x1
    python tools/slider.py scan y x0 x1      brightness above the track, column by column
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import gamewin  # noqa: E402
import menudata  # noqa: E402

args = sys.argv[1:]
_, bgra = gamewin.capture(gamewin.find_window())
if args[0] == "scan":
    y, x0, x1 = map(float, args[1:4])
    H, W = bgra.shape[:2]
    for dy in (0, 3, 5, 7):
        yy = int((y - dy) / menudata.REF_H * H)
        cols = [int(x / menudata.REF_W * W) for x in range(int(x0) - 10, int(x1) + 10, 4)]
        print(f"y-{dy}: " + " ".join(f"{int(bgra[yy, c, :3].max()):3d}" for c in cols))
else:
    y, x0, x1 = map(float, args[:3])
    above = float(args[3]) if len(args) > 3 else 5.0
    print(menudata.slider_knob(bgra, y, x0, x1, above))
