"""OFFLINE, real time: \\ then the first building, Enter places it; then how
soon the scanner's Buildings list has it (placed), and how long after the
game starts it (the bot API) the mod lists the real building. RACE=...
The mod's own thread runs as in a match (searches included)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ["REALTIME"] = "1"
import ptrscan as ps  # noqa: E402
import memplay  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from menutest import RACES  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

memplay.speak = lambda text, interrupt=True: print(f"   {time.monotonic() - T0:6.2f} SAY:", text[:110])
T0 = time.monotonic()
TYPES = {"Supply Depot": 19, "Pylon": 60, "Spawning Pool": 89}


def buildings_list(m):
    subs = m.scanner.subcategories(2)
    return [r.words for r in dict(subs).get("All", [])]


def main():
    global T0
    race = os.environ.get("RACE", "Terran")
    building = RACES[race][3]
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
        m = memplay.MemMatch(game.process.pid, hwnd)
        while m.mem.loop() < 50:
            time.sleep(0.2)
        m.start()
        while m.first:
            time.sleep(0.1)
        front(hwnd)
        m.commands.put("build_menu")
        while m.menu is None:
            time.sleep(0.05)
        for k, (label, _) in enumerate(m.menu["entries"]):
            if label.startswith(building):
                m.menu["index"] = k
        m.commands.put("menu_do")
        while m.placing is None:
            time.sleep(0.05)
        T0 = time.monotonic()
        m.commands.put("pick_menu")
        kind_name = building.split(" ", 2)[-1].replace("into ", "")
        type_id = TYPES[kind_name]
        listed = started = real = None
        while time.monotonic() - T0 < 60 and real is None:
            words = buildings_list(m)
            if listed is None and any("placed" in w for w in words):
                listed = time.monotonic() - T0
                print(f"   {listed:6.2f} listed: {words}")
            obs, _ = game.request(observation=sc.RequestObservation())
            if started is None and any(u.unit_type == type_id for u in obs.observation.raw_data.units):
                started = time.monotonic() - T0
                print(f"   {started:6.2f} the game started it")
            if started is not None and any(w.startswith(kind_name) and "placed" not in w for w in words):
                real = time.monotonic() - T0
                print(f"   {real:6.2f} the mod lists the real one: {words}")
            time.sleep(0.1)
        print(f"RESULT {race}: listed after {listed}, started at {started}, the real one listed at {real}"
              + (f" ({real - started:.2f} s after it started)" if real and started else ""))
        m.stop()
        time.sleep(0.3)
    finally:
        game.close()


if __name__ == "__main__":
    main()
