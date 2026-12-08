"""Which bytes of a drawn thing say it is selected? OFFLINE, stepped game.

The Command Center is selected with a feature-layer click (as a player's
click), the drawn things read before and after; then all SCVs on the screen
with a box. Bytes of the drawn thing (and a little past it) that change on
the selected ones and not on the others are printed.
"""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402

SPAN = 0x800


def step(game, n=4):
    game.request(step=sc.RequestStep(count=n))


def obs(game):
    o, _ = game.request(observation=sc.RequestObservation())
    return o.observation


def act(game, **kw):
    game.request(action=sc.RequestAction(actions=[sc.Action(**kw)]))
    step(game)


def snap(mem):
    return {t.tag: (t, mem.read(t.tag, SPAN)) for t in mem.things(every=True) if t.owner == memreader.SELF}


def screen(wx, wy, cam):
    return int((wx - cam.x) / 24 * 64 + 32), int(32 - (wy - cam.y) / 24 * 64)


def diff(before, after, chosen, label):
    """Offsets that changed on every chosen one and on none of the others."""
    changed_all = None
    others = set()
    for tag, (t, a) in after.items():
        if tag not in before:
            continue
        b = before[tag][1]
        ch = {i for i in range(min(len(a), len(b))) if a[i] != b[i]}
        if tag in chosen:
            changed_all = ch if changed_all is None else changed_all & ch
        else:
            others |= ch
    only = sorted((changed_all or set()) - others)
    print(f"{label}: {len(chosen)} chosen; offsets changed only on them: {[hex(i) for i in only]}")
    for tag in list(chosen)[:3]:
        if tag in before and tag in after:
            print("   ", after[tag][0].kind, [(hex(i), before[tag][1][i], after[tag][1][i]) for i in only])
    return only


def main():
    game = ps.start_game(steps=40)
    try:
        mem = memreader.GameMemory(game.process.pid)
        mem.search(again=True)
        o = obs(game)
        units = o.raw_data.units
        cc = next(u for u in units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        step(game, 8)
        mem.search(again=True)
        cam = obs(game).raw_data.player.camera
        things = {t.tag: t for t in mem.things(every=True) if t.owner == memreader.SELF}
        cc_tag = min(things, key=lambda k: (things[k].x - cc.pos.x) ** 2 + (things[k].y - cc.pos.y) ** 2)
        before = snap(mem)
        click = spatial_pb2.ActionSpatialUnitSelectionPoint(type=spatial_pb2.ActionSpatialUnitSelectionPoint.Select)
        click.selection_screen_coord.x, click.selection_screen_coord.y = screen(cc.pos.x, cc.pos.y, cam)
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_point=click))
        step(game, 4)
        sel = [u.unit_type for u in obs(game).raw_data.units if u.is_selected]
        print("API selected:", sel)
        after = snap(mem)
        a = diff(before, after, {cc_tag}, "Command Center selected")
        # All SCVs on the screen: a box over the whole screen; then the CC is not selected.
        before = after
        box = spatial_pb2.ActionSpatialUnitSelectionRect(selection_add=False)
        r = box.selection_screen_coord.add()
        r.p0.x, r.p0.y, r.p1.x, r.p1.y = 0, 0, 63, 63
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_rect=box))
        step(game, 4)
        o = obs(game)
        chosen_api = [u for u in o.raw_data.units if u.is_selected]
        print("API selected:", [u.unit_type for u in chosen_api])
        after = snap(mem)
        tags = set()
        for u in chosen_api:
            near = min(after, key=lambda k: (after[k][0].x - u.pos.x) ** 2 + (after[k][0].y - u.pos.y) ** 2)
            tags.add(near)
        b = diff(before, after, tags, "SCVs selected")
        c = diff(before, after, {cc_tag}, "Command Center unselected")
        print("common:", sorted(set(a) & set(b) & set(c)))
        for i in range(0x6a8, 0x6b8, 4):
            print(f"   u32 at {hex(i)}: CC before {struct.unpack_from('<I', before[cc_tag][1], i)[0]:#x} "
                  f"after {struct.unpack_from('<I', after[cc_tag][1], i)[0]:#x}; SCVs "
                  f"{sorted({struct.unpack_from('<I', after[t][1], i)[0] for t in tags})}; others "
                  f"{sorted({hex(struct.unpack_from('<I', after[t][1], i)[0]) for t in after if t not in tags and t != cc_tag})[:8]}")
        for i in sorted(set(a) | set(b)):
            if i in c:
                print(f"   offset {hex(i)}: CC {before[cc_tag][1][i]}->{after[cc_tag][1][i]};",
                      "SCVs", [after[t][1][i] for t in list(tags)[:4]],
                      "others", sorted({after[t][1][i] for t in after if t not in tags and t != cc_tag})[:6])
        mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
