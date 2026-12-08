"""Model file name -> unit, for every unit type. OFFLINE game, fog off: the
debug command creates units of every type (in batches, on a grid), and the
drawn objects at their positions give the model names. Saves
data/models.json: {"scv.m3": "SCV", ...}.
"""
import json
import os
import struct
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from actorfields import find_objects  # noqa: E402
from actorowner import model_name  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402
from s2clientprotocol import debug_pb2, common_pb2  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = ("Weapon", "Missile", "Dummy", "Beacon", "Placeholder", "Projectile", "Shape")


def main():
    game = ps.start_game(no_fog=True, steps=8)
    try:
        data, _ = game.request(data=sc.RequestData(unit_type_id=True))
        info, _ = game.request(game_info=sc.RequestGameInfo())
        area = info.start_raw.playable_area
        types = [t for t in data.units if t.available and t.name and not any(s in t.name for s in SKIP)]
        print(f"{len(types)} unit types; playable {area.p0.x},{area.p0.y}..{area.p1.x},{area.p1.y}")
        names = {t.unit_id: t.name for t in data.units}
        table = defaultdict(Counter)
        step = 6.0
        cols = int((area.p1.x - area.p0.x - 10) // step)
        for start in range(0, len(types), 60):
            batch = types[start:start + 60]
            cmds = []
            for n, t in enumerate(batch):
                pos = common_pb2.Point2D(x=area.p0.x + 5 + (n % cols) * step,
                                         y=area.p0.y + 5 + (n // cols) * step)
                cmds.append(debug_pb2.DebugCommand(create_unit=debug_pb2.DebugCreateUnit(
                    unit_type=t.unit_id, owner=1, pos=pos, quantity=1)))
            obs, _ = game.request(observation=sc.RequestObservation())
            before = {u.tag for u in obs.observation.raw_data.units}
            game.request(debug=sc.RequestDebug(debug=cmds))
            game.request(step=sc.RequestStep(count=4))
            obs, _ = game.request(observation=sc.RequestObservation())
            # only the new ones: killing the starting base ends the game
            units = [u for u in obs.observation.raw_data.units if u.tag not in before]
            h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
            blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
            blobs = [b for b in blobs if b[1]]
            for addr, u in find_objects(blobs, units).items():
                m = model_name(h, addr + 0x40)
                if m:
                    table[m][names[u.unit_type]] += 1
            mp.kernel32.CloseHandle(h)
            # clear them for the next batch
            game.request(debug=sc.RequestDebug(debug=[debug_pb2.DebugCommand(
                kill_unit=debug_pb2.DebugKillUnit(tag=[u.tag for u in units]))]))
            game.request(step=sc.RequestStep(count=40))
            print(f"  batch {start // 60 + 1}: {len(units)} units, models so far {len(table)}")
        with open(os.path.join(ROOT, "data", "models_raw.json"), "w", encoding="utf-8") as f:
            json.dump({m: dict(c) for m, c in sorted(table.items())}, f, indent=1)
        out = {m: c.most_common(1)[0][0] for m, c in sorted(table.items())}
        shared = {m: dict(c) for m, c in table.items() if len(c) > 1}
        path = os.path.join(ROOT, "data", "models.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1, sort_keys=True)
        print(f"{len(out)} models saved to {path}; shared by several kinds: {len(shared)}")
        for m, c in list(shared.items())[:15]:
            print("  ", m, c)
        seen = set(out.values())
        print("unit types without a model found:", [t.name for t in types if t.name not in seen][:60])
    finally:
        game.close()


if __name__ == "__main__":
    main()
