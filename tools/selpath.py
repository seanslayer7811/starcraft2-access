"""The selection panel's text: one SCV selected with 33 of 45 health shows
"33/45". OFFLINE game. Finds the string, its holder, the texts held near it
(the unit's name, shields, energy...) and a fixed path to the holder.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uitext import find_text, pointers_to  # noqa: E402
from uipath import gstr, chains_to  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402
from s2clientprotocol import ui_pb2  # noqa: E402


def main():
    game = ps.start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        scv = next(u for u in obs.observation.raw_data.units
                   if u.alliance == raw_pb2.Self and u.unit_type == 45)
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(
            unit_value=debug_pb2.DebugSetUnitValue(unit_value=debug_pb2.DebugSetUnitValue.Life,
                                                   value=33.0, unit_tag=scv.tag))]))
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            unit_command=raw_pb2.ActionRawUnitCommand(ability_id=3665, unit_tags=[scv.tag])))]))
        game.request(step=sc.RequestStep(count=8))
        # Click it on the screen layer (64x64 over 24 world units around the camera).
        from s2clientprotocol import spatial_pb2
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            camera_move=raw_pb2.ActionRawCameraMove(center_world_space=scv.pos)))]))
        game.request(step=sc.RequestStep(count=2))
        obs, _ = game.request(observation=sc.RequestObservation())
        cam = obs.observation.raw_data.player.camera
        now = next(u for u in obs.observation.raw_data.units if u.tag == scv.tag)
        px = int((now.pos.x - cam.x) / 24 * 64 + 32)
        py = int(32 - (now.pos.y - cam.y) / 24 * 64)
        click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
        click.selection_screen_coord.x, click.selection_screen_coord.y = px, py
        game.request(action=sc.RequestAction(actions=[sc.Action(
            action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))]))
        game.request(step=sc.RequestStep(count=8))
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        obs, _ = game.request(observation=sc.RequestObservation())
        ui = obs.observation.ui_data
        print("selected:", ui.WhichOneof("panel"), ui.single.unit if ui.HasField("single") else "")
        import re
        pat = re.compile(rb"[\x05-\xff]\x00\x00\x00\x81\x00\x00\x00([^\x00]{0,200}?(33|45)[^\x00]{0,200}?)\x00")
        seen = set()
        for base, data, _ in blobs:
            for m in pat.finditer(data):
                s = m.group(1)
                if b"33" in s and b"45" in s and s not in seen:
                    seen.add(s)
                    print(f"  {hex(base + m.start())}: {s[:160]!r}")
        objs = [base + m.start() - 0x10 for base, data, _ in blobs
                for m in re.finditer(rb"[\x05-\xff]\x00\x00\x00\x81\x00\x00\x00[^\x00]*33[^\x00]*/[^\x00]*45", data)]
        print("'33 ... /45' objects:", [hex(o) for o in objs])
        if not objs:
            return
        holders = [a for a, t, off in pointers_to(blobs, [o - 8 for o in objs], 0)
                   if not lo <= a < hi and a < 0x7FF000000000]
        print("holders:", [hex(a) for a in holders])
        for holder in holders[:3]:
            print(f"\ntexts held near {hex(holder)}:")
            blob = mp.read(h, holder - 0x800, 0x1000)
            for o in range(0, len(blob) - 7, 8):
                p = struct.unpack_from("<Q", blob, o)[0]
                if 0x10000 < p < 0x7FFFFFFFFFFF:
                    s = gstr(h, p)
                    if s:
                        print(f"  {o - 0x800:+#x}: {s!r}")
            found = chains_to(blobs, holder, lo, hi, 5, 0x400)
            for off, chain in sorted(found, key=lambda f: len(f[1]))[:8]:
                print("  SC2_x64.exe+" + hex(off) + "".join(f" -> +{hex(o)}" for o in chain))
    finally:
        game.close()


if __name__ == "__main__":
    main()
