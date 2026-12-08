"""The command card's buttons as the reader would read them: objects of type
exe+0x2d83090 (CommandButton frames?), each one's name (+0x8 -> +0x58),
flags (+0x48) and slot at +0x380 (button / ability / unit ids). OFFLINE,
stepped (RACE): the town hall, an idle worker, then the worker's build
menu (the B key) if it is Terran/Protoss/Zerg."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from uipath import gstr  # noqa: E402
from checkpaths import q  # noqa: E402
from selpanel import act, select_at  # noqa: E402
from panelvis import settle  # noqa: E402
from cardprobe import instances  # noqa: E402
from cardslots import idof  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import raw_pb2, common_pb2, debug_pb2  # noqa: E402

BUTTON = int(os.environ.get("BUTTON", "0x2d83090"), 16)
SLOT = int(os.environ.get("SLOT", "0x380"), 16)
HALL = {"Protoss": 59, "Terran": 18, "Zerg": 86}
WORKER = {"Protoss": 84, "Terran": 45, "Zerg": 104}


def show(h, frames, label):
    print(f"\n=== {label}")
    for f in frames:
        name = gstr(h, q(h, q(h, f + 8) + 0x58))
        fl = mp.read(h, f + 0x48, 1)[0]
        ids = (idof(h, f + SLOT), idof(h, f + SLOT + 0x10), idof(h, f + SLOT + 0xf0))
        if fl & 0x21 == 0x21 or ids[0]:
            print(f"  {name} flags {fl:#x}{' SHOWN' if fl & 0x21 == 0x21 else ''}: {ids}")


def main():
    race = os.environ.get("RACE", "Terran")
    game = ps.start_game(steps=40)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        hall = next(u for u in units if u.unit_type == HALL[race])
        ws = [u for u in units if u.unit_type == WORKER[race]]
        mid = (sum(u.pos.x for u in ws) / len(ws), sum(u.pos.y for u in ws) / len(ws))
        spot = common_pb2.Point2D(x=2 * hall.pos.x - mid[0], y=2 * hall.pos.y - mid[1])
        game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
            unit_type=WORKER[race], owner=1, pos=spot, quantity=1))]))
        game.request(step=sc.RequestStep(count=4))
        obs, _ = game.request(observation=sc.RequestObservation())
        worker = min((u for u in obs.observation.raw_data.units if u.unit_type == WORKER[race]),
                     key=lambda u: (u.pos.x - spot.x) ** 2 + (u.pos.y - spot.y) ** 2)
        act(game, action_raw=raw_pb2.ActionRaw(camera_move=raw_pb2.ActionRawCameraMove(
            center_world_space=common_pb2.Point(x=hall.pos.x, y=hall.pos.y))))
        t0 = time.time()
        frames = instances(h, lo + BUTTON)
        print(f"{len(frames)} objects of the type ({time.time() - t0:.1f} s)")
        print("selected", select_at(game, hall.pos))
        settle(game)
        show(h, frames, "town hall")
        print("selected", select_at(game, worker.pos))
        settle(game)
        show(h, frames, "worker")
        if os.environ.get("KEYS"):
            import ctypes
            from minimapcal import window_of, front
            hwnd = window_of(game.process.pid)
            front(hwnd)
            for ch in os.environ["KEYS"]:
                vk = ord(ch.upper())
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
                settle(game)
            show(h, frames, f"after keys {os.environ['KEYS']}")
    finally:
        game.close()


if __name__ == "__main__":
    main()
