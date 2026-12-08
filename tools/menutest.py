"""The Enter and backslash menus, OFFLINE, real time, in the game's window
(it comes to the front; this clicks and presses keys in it). The bot API
says what happened. RACE=Terran|Protoss|Zerg.

  1. Enter on the town hall: its menu; train a worker (Zerg: Select Larva,
     then Morph to Drone in the larva's menu) -> something trains.
  2. Backslash: the build menu of the nearest worker; the first building;
     Enter places it -> a worker has a build order (or the building appears).
  3. Enter on a worker: Move; the pick moved to B2; Enter -> a move order.
"""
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

RACES = {
    #          hall,             worker,  train steps,                         first building
    "Terran": ("Command Center", "SCV", ["Train SCV"], "Build Supply Depot"),
    "Protoss": ("Nexus", "Probe", ["Warp In Probe"], "Warp In Pylon"),
    "Zerg": ("Hatchery", "Drone", ["Select Larva", "Morph to Drone"], "Mutate into Spawning Pool"),
}
GATHER = {295, 296, 298, 299, 1183, 1184, 3666, 3667}
WORKERS = {45, 84, 104}


def api(game):
    obs, _ = game.request(observation=sc.RequestObservation())
    return obs.observation.raw_data.units


def pick(m, category, want):
    """Move the scanner to the first thing in `category` whose words start with `want`."""
    m.scanner.category, m.scanner.sub, m.scanner.index = category, 0, 0
    m.scanner.picked = None
    for _ in range(40):
        m.do_item_next()
        p = m.scanner.picked
        if p is not None and p.words.startswith(want):
            return p
    return None


def menu_choose(m, start):
    for k, (label, _) in enumerate(m.menu["entries"] if m.menu else []):
        if label.startswith(start):
            m.menu["index"] = k
            m.do_menu_do()
            return True
    print("   no entry", start)
    return False


def busy(game):
    """Everything with an order that isn't gathering: (type, [abilities])."""
    return [(u.unit_type, [o.ability_id for o in u.orders]) for u in api(game)
            if u.alliance == 1 and u.orders and not {o.ability_id for o in u.orders} & GATHER]


def main():
    race = os.environ.get("RACE", "Terran")
    hall, worker, train, building = RACES[race]
    game = ps.start_game(mapname=os.environ.get("MAP", "10000 Feet"), steps=60)
    try:
        hwnd = None
        for _ in range(40):
            hwnd = window_of(game.process.pid)
            if hwnd:
                break
            time.sleep(0.5)
        front(hwnd)
        from s2clientprotocol import debug_pb2
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(game_state=debug_pb2.minerals)]))
        time.sleep(0.5)
        m = memplay.MemMatch(game.process.pid, hwnd)
        end = time.monotonic() + 20
        while m.mem.loop() < 50 and time.monotonic() < end:
            time.sleep(0.2)                    # a real-time game takes clicks once its clock runs
        m.mem.search(again=True)
        print("card frames found:", len(m.mem.card_frames))
        m._update()
        m._update()
        # 1. the town hall
        p = pick(m, 2, hall)
        print("picked", p and p.words)
        front(hwnd)
        m.do_pick_menu()
        for step in train:
            print("   menu:", [e[0][:60] for e in (m.menu or {}).get("entries", [])])
            menu_choose(m, step)
            time.sleep(0.5)
        print("1. busy after training:", busy(game))
        # 2. backslash: the first building
        m.menu = None
        front(hwnd)
        m.scanner.picked = None
        m.do_build_menu()
        print("   menu:", [e[0][:50] for e in (m.menu or {}).get("entries", [])])
        menu_choose(m, building)
        if m.placing:
            m.do_place()
        time.sleep(0.8)
        print("2. busy after placing:", busy(game))
        # 3. a worker: Move to B2
        m.placing = None
        m.menu = None
        p = pick(m, 1, worker)
        print("picked", p and p.words)
        front(hwnd)
        m.do_pick_menu()
        print("   menu:", [e[0][:40] for e in (m.menu or {}).get("entries", [])])
        menu_choose(m, "Move")
        m.scanner.category, m.scanner.sub, m.scanner.index = 0, 0, 0
        m.scanner.picked = None
        m.do_item_next()
        m.do_item_next()
        target = m.scanner.picked
        front(hwnd)
        m.do_pick_menu()
        time.sleep(0.4)
        sel = [(u.unit_type, [(o.ability_id, round(o.target_world_space_pos.x), round(o.target_world_space_pos.y))
                              for o in u.orders]) for u in api(game) if u.is_selected]
        print(f"3. target {target.words} at {target.pos.x:.0f},{target.pos.y:.0f}: selected {sel}")
        m.mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
