"""OFFLINE: a Refinery made with the debug API next to the main, three SCVs
sent to it; then the drawn SCVs (tags, shown flag, place) as they come and
go, against the bot API's SCV count, to see what a gas trip does in memory."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader as mr  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc, debug_pb2, raw_pb2  # noqa: E402
from s2clientprotocol import common_pb2  # noqa: E402


def units(game):
    obs, _ = game.request(observation=sc.RequestObservation())
    return obs.observation.raw_data.units


def main():
    game = ps.start_game(steps=40)
    try:
        us = units(game)
        cc = next(u for u in us if u.unit_type == 18)
        geyser = min((u for u in us if u.unit_type in (342, 343, 344, 880, 881, 1981, 1982)),
                     key=lambda g: (g.pos.x - cc.pos.x) ** 2 + (g.pos.y - cc.pos.y) ** 2)
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=20, owner=1, pos=common_pb2.Point2D(x=geyser.pos.x, y=geyser.pos.y), quantity=1))]))
        for _ in range(20):
            game.request(step=sc.RequestStep(count=8))
        us = units(game)
        ref = next(u for u in us if u.unit_type == 20)
        scvs = [u for u in us if u.unit_type == 45][:3]
        game.request(action=sc.RequestAction(actions=[sc.Action(action_raw=raw_pb2.ActionRaw(
            unit_command=raw_pb2.ActionRawUnitCommand(ability_id=1, target_unit_tag=ref.tag,
                                                      unit_tags=[s.tag for s in scvs])))]))
        m = mr.GameMemory(game.process.pid)
        m.search(again=True)
        last = {}
        for step in range(120):
            game.request(step=sc.RequestStep(count=6))
            if step % 10 == 0:
                m.search()
            now = {t.tag: t for t in m.things() if t.kind == "SCV" and t.owner == mr.SELF}
            for tag in now.keys() - last.keys():
                t = now[tag]
                print(f"step {step}: + {tag:#x} shown {t.shown} at {t.x:.1f},{t.y:.1f}")
            for tag in last.keys() - now.keys():
                t = last[tag]
                print(f"step {step}: - {tag:#x} at {t.x:.1f},{t.y:.1f}")
            for tag in now.keys() & last.keys():
                if now[tag].shown != last[tag].shown:
                    print(f"step {step}: shown {last[tag].shown} -> {now[tag].shown} {tag:#x} at {now[tag].x:.1f},{now[tag].y:.1f}")
            if step % 20 == 0:
                api = sum(1 for u in units(game) if u.unit_type == 45)
                print(f"step {step}: drawn SCVs {len(now)} (shown {sum(t.shown for t in now.values())}), API {api}")
            last = now
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
