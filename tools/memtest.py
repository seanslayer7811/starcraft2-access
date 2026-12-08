"""src/memreader.py against an OFFLINE game: what it reads vs the bot API.

    memtest.py [map] [fog]     fog: keep the fog on (default off: all drawn)

Also: units killed are gone from the reading, units made appear (after a
search for new areas), and with the fog on, which enemies are drawn.
"""
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import ptrscan as ps  # noqa: E402
import memreader  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, common_pb2  # noqa: E402


def compare(m, o, label):
    things = m.things()
    units = [u for u in o.raw_data.units]
    missing = [(u.owner, u.unit_type, round(u.pos.x, 1), round(u.pos.y, 1)) for u in units
               if not any(abs(t.x - u.pos.x) < 0.5 and abs(t.y - u.pos.y) < 0.5 for t in things)]
    extra = [t for t in things if not any(
        abs(t.x - u.pos.x) < 0.5 and abs(t.y - u.pos.y) < 0.5 for u in units)]
    print(f"{label}: memory {len(things)} things {Counter(t.owner for t in things)}; API {len(units)} "
          f"{Counter(u.owner for u in units)}")
    print(f"   API units not read: {len(missing)} {Counter(x[1] for x in missing).most_common(10)}")
    print(f"   read but not in the API: {len(extra)} {[repr(t) for t in extra][:12]}")
    return things


def main():
    mapname = sys.argv[1] if len(sys.argv) > 1 else "10000 Feet"
    fog = len(sys.argv) > 2 and sys.argv[2] == "fog"
    game = ps.start_game(mapname=mapname, no_fog=not fog)
    try:
        m = memreader.GameMemory(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        o = obs.observation
        print("loop: memory", m.loop(), "API", o.game_loop)
        print("top bar:", m.top_bar(), "API", o.player_common.minerals, o.player_common.vespene,
              o.player_common.food_used, o.player_common.food_cap)
        t = time.monotonic()
        m.search(again=True)
        print(f"first search {time.monotonic() - t:.1f} s")
        cam = o.raw_data.player.camera
        print("camera: memory", m.camera(), "API", round(cam.x, 2), round(cam.y, 2))
        t = time.monotonic()
        things = compare(m, o, "start")
        print(f"   (read in {time.monotonic() - t:.3f} s)")
        print("   kinds:", Counter((t.owner, t.kind) for t in things).most_common(12))
        # Kill five SCVs, make ten marines.
        scvs = [u for u in o.raw_data.units if u.unit_type == 45][:5]
        cc = next(u for u in o.raw_data.units if u.unit_type == 18)
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(kill_unit=debug_pb2.DebugKillUnit(tag=[u.tag for u in scvs])),
            debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
                unit_type=48, owner=1, pos=common_pb2.Point2D(x=cc.pos.x + 5, y=cc.pos.y), quantity=10))]))
        game.request(step=sc.RequestStep(count=22 * 10))
        t = time.monotonic()
        m.search(again=True)
        print(f"search for new areas {time.monotonic() - t:.2f} s")
        obs, _ = game.request(observation=sc.RequestObservation())
        things = compare(m, obs.observation, "10 s later (5 SCVs killed, 10 marines made)")
        print("   SCVs", sum(1 for t in things if t.kind == "SCV"), "marines",
              sum(1 for t in things if t.kind == "Marine"))
        print("loop", m.loop(), "API", obs.observation.game_loop, "top bar", m.top_bar())
        unknown = Counter(t.model for t in m.things(every=True) if t.kind is None)
        print("models not in the table:", [k for k, _ in unknown.most_common(60)
                                           if not k.startswith(("decal", "aibeacon"))][:40])
        if fog:
            game.request(step=sc.RequestStep(count=22 * 60))
            m.search(again=True)
            obs, _ = game.request(observation=sc.RequestObservation())
            enemy = [u for u in obs.observation.raw_data.units if u.alliance == 4]
            print("a minute later: API enemies", Counter((u.unit_type, u.display_type) for u in enemy))
            print("memory enemies", Counter(t.kind for t in m.things() if t.owner == memreader.ENEMY))
        m.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
