"""What does a shown wireframe button hold? OFFLINE, stepped. The CC and the
SCVs are selected together (box, then the CC added with a toggle click); the
buttons (type exe+0x2d8ede0) are found, and for the shown ones the strings
and drawn things reachable from their first 0x400 bytes (two pointer levels)
printed, to find what says the unit or its kind."""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act  # noqa: E402
from panelvis import settle  # noqa: E402
from wireframes import box, selected  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

BUTTON = 0x2d8ede0


def buttons(h, lo):
    out = []
    vt = lo + BUTTON
    for base, size, _ in mp.regions(h):
        data = mp.read(h, base, size)
        if not data:
            continue
        a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
        for k in np.nonzero(a == vt)[0]:
            out.append(base + int(k) * 8)
    return sorted(out)


def text_at(h, p):
    s = mp.read(h, p, 0x60)
    for off in (0, 0x10):
        t = gstr(h, p - 0x10 + off) if False else None
    return None


def main():
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        mem = memreader.GameMemory(game.process.pid)
        mem.search(again=True)
        actors = {t.tag: t for t in mem.things(every=True)}
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        box(game, 0, 0, 63, 63)
        obs, _ = game.request(observation=sc.RequestObservation())
        cam = obs.observation.raw_data.player.camera
        click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Toggle)
        click.selection_screen_coord.x = int((cc.pos.x - cam.x) / 24 * 64 + 32)
        click.selection_screen_coord.y = int(32 - (cc.pos.y - cam.y) / 24 * 64)
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))
        settle(game)
        print("selected:", selected(game))
        bs = buttons(h, lo)
        shown = [b for b in bs if mp.read(h, b + 0x48, 1)[0] & 0x21 == 0x21]
        print(f"{len(bs)} buttons, {len(shown)} shown; first at {hex(bs[0])}, spacing "
              f"{sorted({bs[i + 1] - bs[i] for i in range(len(bs) - 1)})[:5]}")
        print("shown indexes:", [bs.index(b) for b in shown])
        for b in shown[:2] + shown[-1:]:
            print(f"\nbutton {hex(b)} (index {bs.index(b)}):")
            blob = mp.read(h, b, 0x400)
            for o in range(0, len(blob), 8):
                v = struct.unpack_from("<Q", blob, o)[0]
                if not 0x10000 < v < 0x7FFFFFFFFFFF or lo <= v < hi:
                    continue
                if v in actors:
                    print(f"   +{o:#x} -> drawn thing {actors[v].kind} {actors[v].model}")
                    continue
                s = gstr(h, v)
                if s:
                    print(f"   +{o:#x} -> text {s!r}")
                    continue
                inner = mp.read(h, v, 0x100)
                for o2 in range(0, len(inner) - 7, 8):
                    w = struct.unpack_from("<Q", inner, o2)[0]
                    if w in actors:
                        print(f"   +{o:#x} -> +{o2:#x} -> drawn thing {actors[w].kind}")
                    elif 0x10000 < w < 0x7FFFFFFFFFFF and not lo <= w < hi:
                        s2 = gstr(h, w)
                        if s2:
                            print(f"   +{o:#x} -> +{o2:#x} -> text {s2!r}")
            ints = [(o, struct.unpack_from("<I", blob, o)[0]) for o in range(0x100, 0x400, 4)]
            print("   small ints:", [(hex(o), v) for o, v in ints if 0 < v < 2000][:40])
        mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
