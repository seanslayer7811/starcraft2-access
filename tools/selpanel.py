"""Where is the selected unit's panel text (name, "1500/1500" health)? OFFLINE,
stepped game. The Command Center is selected with a feature-layer click; game
strings holding its health and name are found, with what points to them and
the strings near those holders. Then a fixed path from the game program to a
holder of the health text is searched (as uipath.py did for the top bar).

    selpanel.py [levels] [reach]
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uitext import find_text, pointers_to, strings_near  # noqa: E402
from uipath import gstr, chains_to  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402


def act(game, **kw):
    game.request(action=sc.RequestAction(actions=[sc.Action(**kw)]))
    if os.environ.get("REALTIME"):
        import time
        time.sleep(0.3)
    else:
        game.request(step=sc.RequestStep(count=6))


def select_at(game, pos):
    obs, _ = game.request(observation=sc.RequestObservation())
    cam = obs.observation.raw_data.player.camera
    click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
    click.selection_screen_coord.x = int((pos.x - cam.x) / 24 * 64 + 32)
    click.selection_screen_coord.y = int(32 - (pos.y - cam.y) / 24 * 64)
    act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))
    obs, _ = game.request(observation=sc.RequestObservation())
    return [u.unit_type for u in obs.observation.raw_data.units if u.is_selected]


def show(h, blobs, lo, hi, text):
    objs = find_text(blobs, text)
    print(f"\n'{text}': {len(objs)} string objects")
    holders = []
    if not objs:
        import re
        pat = re.compile(rb"[\x05-\xff]\x00\x00\x00\x81\x00\x00\x00([^\x00]{0,60}" + re.escape(text.encode()[:4])
                         + rb"[^\x00]{0,60})\x00")
        seen = set()
        for _, data, _ in blobs:
            for m in pat.finditer(data):
                seen.add(m.group(1)[:90])
        print("   strings holding", text[:4], ":", sorted(seen)[:30])
        return holders
    for a, t, off in pointers_to(blobs, objs, 0x10):
        if lo <= a < hi:
            continue
        holders.append(a)
        near = [s for _, s in strings_near(h, a, 0x180)]
        print(f"  {hex(t)} held at {hex(a)} (+{off:#x}); near: {near[:14]}")
    return holders


def main():
    levels = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    reach = int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x400
    game = ps.start_game(steps=40)
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        print("selected:", select_at(game, cc.pos))
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        hp = f"{int(cc.health)} / {int(cc.health_max)}"
        holders = show(h, blobs, lo, hi, hp)
        show(h, blobs, lo, hi, "Command Center")
        if "find" in sys.argv:
            return
        for holder in holders[:3]:
            print(f"\nchains to {hex(holder)}:")
            found = chains_to(blobs, holder, lo, hi, levels, reach)
            for off, chain in sorted(found, key=lambda f: len(f[1]))[:12]:
                print("  SC2_x64.exe+" + hex(off) + "".join(f" -> +{hex(o)}" for o in chain))
            if found:
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "selpanel.txt"), "a") as f:
                    for off, chain in found:
                        f.write(hex(off) + " " + " ".join(hex(o) for o in chain) + "\n")
                    f.write("\n")
    finally:
        game.close()


if __name__ == "__main__":
    main()
