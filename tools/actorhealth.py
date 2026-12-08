"""Health of a drawn unit: set units' health with the API's debug commands
(SCVs 11, 22, 33, 44; the Command Center 777), then look near each drawn
unit for that number: float, fixed point (x4096), whole number, or the
fraction of full health. OFFLINE game.
"""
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
from s2clientprotocol import debug_pb2  # noqa: E402
from s2clientprotocol import raw_pb2  # noqa: E402

AROUND = 0x400


def forms(life, most):
    return {
        "float": struct.pack("<f", life),
        "fixed": struct.pack("<i", round(life * 4096)),
        "int": struct.pack("<i", int(life)),
        "fraction": struct.pack("<f", life / most),
    }


def main():
    game = ps.start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        mine = [u for u in units if u.alliance == raw_pb2.Self]
        scvs = [u for u in mine if u.unit_type == 45][:4]
        cc = next(u for u in mine if u.unit_type == 18)
        setting = {u.tag: v for u, v in zip(scvs, (11.0, 22.0, 33.0, 44.0))}
        setting[cc.tag] = 777.0
        game.request(debug=sc.RequestDebug(debug=[
            debug_pb2.DebugCommand(unit_value=debug_pb2.DebugSetUnitValue(
                unit_value=debug_pb2.DebugSetUnitValue.Life, value=v, unit_tag=t))
            for t, v in setting.items()]))
        game.request(step=sc.RequestStep(count=4))
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        now = {u.tag: u for u in units}
        print("health now:", {hex(t): now[t].health for t in setting})
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objects = find_objects(blobs, units)
        hits = defaultdict(set)
        full = Counter()
        for addr, u in objects.items():
            if u.tag not in setting:
                continue
            e = addr + 0x40
            m = model_name(h, e)
            if not m or m.startswith("aibeacon"):
                continue
            full[u.tag] += 1
            want = forms(now[u.tag].health, now[u.tag].health_max)
            around = mp.read(h, e - AROUND, 2 * AROUND)
            places = [(f"E", around, -AROUND)]
            for o in range(0, len(around) - 7, 8):
                p = struct.unpack_from("<Q", around, o)[0]
                if 0x10000 < p < 0x7FFFFFFFFFFF:
                    places.append((f"*(E{o - AROUND:+#x})", mp.read(h, p, 0x400), 0))
            for where, blob, shift in places:
                for name, pat in want.items():
                    i = blob.find(pat)
                    while i != -1:
                        if i % 4 == 0:
                            hits[f"{where}{i + shift:+#x} {name}"].add(u.tag)
                        i = blob.find(pat, i + 1)
        print(f"drawn: {len(full)} of {len(setting)} units")
        # Each changed unit's fraction of full health, anywhere: one list of bars?
        for t in setting:
            u = now[t]
            import numpy as np
            frac = u.health / u.health_max
            where = []
            for base, data, kind in blobs:
                if base >= 0x7FF000000000:          # the game's and Windows' code
                    continue
                arr = np.frombuffer(data, dtype="<f4", count=len(data) // 4)
                with np.errstate(invalid="ignore"):
                    k = np.nonzero(np.abs(arr - frac) < 2e-4)[0]
                where += [base + int(i) * 4 for i in k[:12]]
                if len(where) >= 12:
                    break
            print(f"fraction {u.health / u.health_max:.4f} ({u.health:.0f}): {[hex(a) for a in where]}")
        # Anywhere in memory: the 777 of the Command Center, in every form.
        for name, pat in forms(777.0, 1500.0).items():
            where = []
            for base, data, kind in blobs:
                i = data.find(pat)
                while i != -1 and len(where) < 40:
                    if i % 4 == 0:
                        where.append((base + i, kind))
                    i = data.find(pat, i + 1)
            print(f"777 as {name}: {len(where)} places", [hex(a) for a, _ in where[:6]])
        for key, tags in sorted(hits.items(), key=lambda kv: -len(kv[1]))[:20]:
            print(f"  {key}: {len(tags)} units")
    finally:
        game.close()


if __name__ == "__main__":
    main()
