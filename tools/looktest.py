"""End and [ in memplay, OFFLINE, real time, in the game's window (it comes
to the front; this clicks in it). The bot API says where the camera went and
what got selected."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ["REALTIME"] = "1"
import ptrscan as ps  # noqa: E402
import memplay  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

memplay.speak = lambda text, interrupt=True: print("   SAY:", text)


def api(game):
    obs, _ = game.request(observation=sc.RequestObservation())
    c = obs.observation.raw_data.player.camera
    sel = [u for u in obs.observation.raw_data.units if u.is_selected]
    return (round(c.x, 1), round(c.y, 1)), sel


def main():
    game = ps.start_game(mapname=os.environ.get("MAP", "Lava Flow"), steps=60)
    try:
        hwnd = None
        for _ in range(40):
            hwnd = window_of(game.process.pid)
            if hwnd:
                break
            time.sleep(0.5)
        front(hwnd)
        m = memplay.MemMatch(game.process.pid, hwnd)
        m.mem.search(again=True)
        m._update()
        m._update()
        # Bases, B3: End.
        m.do_category_prev()       # from Bases backwards to Objects... go to Bases explicitly
        m.scanner.category = 0
        m.scanner.sub = m.scanner.index = 0
        m.do_item_next()
        m.do_item_next()
        pick = m.scanner.picked.pos
        front(hwnd)
        m.do_look()
        time.sleep(0.4)
        cam, _ = api(game)
        print(f"End on {m.scanner.picked.words}: pick {pick.x:.1f},{pick.y:.1f}; camera now {cam}; "
              f"memory camera {m.mem.camera()}")
        # Units: an SCV, [ selects it.
        m.scanner.category, m.scanner.sub, m.scanner.index = 1, 0, 0
        m.scanner.picked = None
        m.do_item_next()
        m.do_item_next()
        scv = m.scanner.picked
        front(hwnd)
        m._watch_selection()
        now = m._pick_place()
        print(f"   SCV now {now.x:.1f},{now.y:.1f}; camera {m.mem.camera()}; screen spot {m.screen_point(now)}")
        m.do_click_left()
        time.sleep(0.4)
        m._watch_selection()
        m.do_selection()
        cam, sel = api(game)
        print(f"[ on {scv.words} at {scv.pos.x:.1f},{scv.pos.y:.1f}: camera {cam}; selected "
              f"{[(u.unit_type, round(u.pos.x, 1), round(u.pos.y, 1)) for u in sel]}")
        # ] sends it to the mineral line of B2.
        m.scanner.category, m.scanner.sub, m.scanner.index = 0, 0, 1
        m.scanner.picked = None
        m.do_item_next()
        target = m.scanner.picked
        front(hwnd)
        m.do_click_right()
        time.sleep(0.5)
        obs, _ = game.request(observation=sc.RequestObservation())
        orders = [(u.unit_type, [(o.ability_id, round(o.target_world_space_pos.x), round(o.target_world_space_pos.y))
                                 for o in u.orders]) for u in obs.observation.raw_data.units if u.is_selected]
        print(f"] on {target.words} at {target.pos.x:.1f},{target.pos.y:.1f}: selected units' orders {orders}")
        m.mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
