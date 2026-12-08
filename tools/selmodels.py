"""Are selection circles drawn things of their own? OFFLINE, stepped. Counts
every drawn model (all actors, with or without a kind) with nothing new
selected, with the CC selected and with the 12 SCVs selected; prints the
models whose counts change."""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, spatial_pb2  # noqa: E402


def models(mem):
    mem.search(again=True)
    c = Counter()
    vt = mem.lo + memreader.ACTOR_TYPE
    import numpy as np
    import struct
    for base, size in mem.areas.items():
        data = mem.read(base, size)
        a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
        for k in np.nonzero(a == vt)[0]:
            i = int(k) * 8
            obj = data[i:i + memreader.OBJ_SIZE]
            if len(obj) < memreader.OBJ_SIZE or not mem._alive(obj, base + i):
                continue
            mp = struct.unpack_from("<Q", obj, 0x40 + 0x118)[0]
            c[mem.model_of(mp) if memreader._ok(mp) else "?"] += 1
    return c


def main():
    game = ps.start_game(steps=40)
    try:
        mem = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=cc.pos.x, y=cc.pos.y))))
        settle(game)
        base = models(mem)
        select_at(game, cc.pos)
        settle(game)
        one = models(mem)
        box = spatial_pb2.ActionSpatialUnitSelectionRect(selection_add=False)
        r = box.selection_screen_coord.add()
        r.p0.x, r.p0.y, r.p1.x, r.p1.y = 0, 0, 63, 63
        act(game, action_feature_layer=spatial_pb2.ActionSpatial(unit_selection_rect=box))
        settle(game)
        grp = models(mem)
        for m in sorted(set(base) | set(one) | set(grp), key=str):
            if not (base[m] == one[m] == grp[m]):
                print(f"   {m}: nothing {base[m]}, CC {one[m]}, SCVs {grp[m]}")
        print("totals", sum(base.values()), sum(one.values()), sum(grp.values()))
        mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
