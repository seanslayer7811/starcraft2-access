"""Test the shown/hidden candidates the other way round. OFFLINE, fog on:
your marines next to the enemy's main (its drones in sight), enemy
zerglings made far from anything of yours (hidden). Then the marines walk
away: are the drones hidden again? For each candidate field, how often it
agrees with the API (listed and Visible = shown)."""
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, common_pb2, raw_pb2  # noqa: E402

CANDIDATES = {
    "a9 != 0": lambda o: o[0xa9] != 0,
    "338 & 8": lambda o: bool(o[0x338] & 8),
    "3a0 == 0": lambda o: o[0x3a0] == 0,
    "4d8 == 0": lambda o: o[0x4d8] == 0,
    "1f4 != -1": lambda o: struct.unpack_from("<I", o, 0x1f4)[0] != 0xFFFFFFFF,
    "391 != 0": lambda o: o[0x391] != 0,
}


def check(m, api, label):
    shown_api = [u for u in api if u.display_type == raw_pb2.Visible and u.owner in (1, 2)]
    things = [t for t in m.things() if t.owner in (memreader.SELF, memreader.ENEMY)
              and t.kind not in ("XelNagaTower",)]
    truth = {}
    for t in things:
        truth[t.tag] = any(abs(t.x - u.pos.x) < 0.3 and abs(t.y - u.pos.y) < 0.3 for u in shown_api)
    print(f"{label}: {Counter((t.kind, truth[t.tag]) for t in things)}")
    for name, f in CANDIDATES.items():
        right = sum(1 for t in things if f(m.read(t.tag, 0x600)) == truth[t.tag])
        print(f"   {name}: right for {right} of {len(things)}")


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Ashen Cradle"), no_fog=False)
    try:
        m = memreader.GameMemory(game.process.pid)
        info, _ = game.request(game_info=sc.RequestGameInfo())
        enemy_start = info.start_raw.start_locations[0]
        obs, _ = game.request(observation=sc.RequestObservation())
        cc = next(u for u in obs.observation.raw_data.units if u.unit_type == 18)
        a = info.start_raw.playable_area
        far = common_pb2.Point2D(x=(a.p0.x + a.p1.x) / 2, y=(a.p0.y + a.p1.y) / 2)
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
                unit_type=48, owner=1, pos=common_pb2.Point2D(x=enemy_start.x, y=enemy_start.y), quantity=4)),
            debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
                unit_type=105, owner=2, pos=far, quantity=6))]))
        game.request(step=sc.RequestStep(count=40))
        m.search(again=True)
        obs, _ = game.request(observation=sc.RequestObservation())
        check(m, obs.observation.raw_data.units, "marines at the enemy base")
        marines = [u.tag for u in obs.observation.raw_data.units if u.unit_type == 48]
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            unit_command=raw_pb2.ActionRawUnitCommand(ability_id=16, unit_tags=marines,
                                                      target_world_space_pos=common_pb2.Point2D(x=cc.pos.x, y=cc.pos.y))))]))
        game.request(step=sc.RequestStep(count=22 * 25))
        m.search(again=True)
        obs, _ = game.request(observation=sc.RequestObservation())
        check(m, obs.observation.raw_data.units, "marines walked away")
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
