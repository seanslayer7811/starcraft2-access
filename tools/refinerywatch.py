"""OFFLINE, real time: place a building through the mod (BUILD=Refinery by
default), then for 70 s compare what the mod lists with a full search done
by a second reader, to see when a building's drawn thing changes and how
long the mod takes to find the new one."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ["REALTIME"] = "1"
import ptrscan as ps  # noqa: E402
import memplay  # noqa: E402
import memreader as mr  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

T0 = time.monotonic()
memplay.speak = lambda text, interrupt=True: print(f"   {time.monotonic() - T0:6.2f} SAY:", text[:100])


def main():
    global T0
    want = os.environ.get("BUILD", "Refinery")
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
            if label.startswith("Build " + want) or label.startswith("Warp In " + want) or \
                    label.startswith("Mutate into " + want):
                m.menu["index"] = k
        m.commands.put("menu_do")
        while m.placing is None:
            time.sleep(0.05)
        T0 = time.monotonic()
        m.commands.put("pick_menu")
        full = mr.GameMemory(game.process.pid)
        last = None
        while time.monotonic() - T0 < 70:
            mod = sorted((u.tag, getattr(u, "planned", False)) for u in m.units if u.unit_type == want)
            full.forget()
            full.search(again=True)
            true = sorted(t.tag for t in full.things() if t.kind == want and t.owner == mr.SELF)
            obs, _ = game.request(observation=sc.RequestObservation())
            api = [round(u.build_progress, 2) for u in obs.observation.raw_data.units
                   if u.alliance == 1 and want.lower() in str(u.unit_type).lower() or u.unit_type in (20, 61, 88)]
            now = (mod, true)
            if now != last:
                where = []
                for t in true:
                    area = next((b for b, s in m.mem.areas.items() if b <= t < b + s), None)
                    looked = any(b <= t < b + s for b, s in m.mem.looked)
                    where.append(f"{t:#x} in a known area: {area is not None}, area looked at: {looked}")
                print(f"{time.monotonic() - T0:6.2f} mod {[(hex(t), p) for t, p in mod]} | true {[hex(t) for t in true]}"
                      f" | api progress {api} | {where}")
                last = now
            time.sleep(0.3)
        full.close()
        m.stop()
        time.sleep(0.3)
    finally:
        game.close()


if __name__ == "__main__":
    main()
