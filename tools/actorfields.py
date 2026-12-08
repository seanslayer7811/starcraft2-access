"""Which bytes of a unit's model object (actor), or of an object it points
to, hold the unit's type, owner, health and id? OFFLINE bot-API game.

For every actor found (x, y, height, 1.0 at +0x40), each 4-byte field at
+0..+0x400 of the actor, and of every object an 8-byte pointer in the actor
leads to, is compared with the API's values for that unit. Fields that match
for many actors are printed: "actor+0x88" or "actor+0x30 -> +0x1c".
"""
import os
import struct
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

ENTRY = 0x40
SPAN = 0x400


def find_objects(blobs, units):
    one = struct.pack("<f", 1.0)
    by_xy = {struct.pack("<ff", u.pos.x, u.pos.y): u for u in units}
    xs = np.array(sorted({struct.unpack("<I", struct.pack("<f", u.pos.x))[0] for u in units}),
                  dtype=np.uint32)
    objects = {}
    for base, data, _ in blobs:
        arr = np.frombuffer(data, dtype="<u4", count=len(data) // 4)
        for k in np.nonzero(np.isin(arr, xs))[0]:
            i = int(k) * 4
            u = by_xy.get(data[i:i + 8])
            if u is not None and data[i + 12:i + 16] == one and i >= ENTRY:
                objects[base + i - ENTRY] = u
    return objects


def wanted(u):
    """The values to look for: name -> set of 4-byte patterns."""
    out = {
        "type": {struct.pack("<I", u.unit_type), struct.pack("<HH", u.unit_type, 0)},
        "owner": {struct.pack("<I", u.owner)},
        "tag32": {struct.pack("<I", u.tag & 0xFFFFFFFF)},
        "tag>>18": {struct.pack("<I", u.tag >> 18)},
    }
    if u.health_max > 0:
        out["health float"] = {struct.pack("<f", u.health)}
        out["health fixed"] = {struct.pack("<i", round(u.health * 4096))}
        out["healthmax float"] = {struct.pack("<f", u.health_max)}
        out["healthmax fixed"] = {struct.pack("<i", round(u.health_max * 4096))}
    if u.mineral_contents:
        out["minerals left"] = {struct.pack("<I", u.mineral_contents)}
    return out


def main():
    game = ps.start_game()
    try:
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        blobs = [(b, mp.read(h, b, s), k) for b, s, k in mp.regions(h)]
        blobs = [b for b in blobs if b[1]]
        objects = find_objects(blobs, units)
        print(f"{len(objects)} actors for {len(units)} units")
        score = defaultdict(Counter)       # property -> Counter(field path)
        units_hit = defaultdict(lambda: defaultdict(set))
        for addr, u in objects.items():
            want = wanted(u)
            actor = mp.read(h, addr, SPAN)
            if len(actor) < SPAN:
                continue
            places = [("actor", actor)]
            for off in range(0, SPAN, 8):
                p = struct.unpack_from("<Q", actor, off)[0]
                if 0x10000 < p < 0x7FFFFFFFFFFF:
                    blob = mp.read(h, p, SPAN)
                    if len(blob) == SPAN:
                        places.append((f"actor+{hex(off)} ->", blob))
            for where, blob in places:
                for f in range(0, SPAN, 4):
                    cell = blob[f:f + 4]
                    for name, pats in want.items():
                        if cell in pats:
                            key = f"{where} +{hex(f)}"
                            score[name][key] += 1
                            units_hit[name][key].add(u.tag)
        for name in ("type", "owner", "tag32", "tag>>18", "health float", "health fixed",
                     "healthmax float", "healthmax fixed", "minerals left"):
            best = sorted(score[name].items(), key=lambda kv: -len(units_hit[name][kv[0]]))[:6]
            print(f"\n{name}:")
            for key, n in best:
                print(f"  {key}: {n} actors, {len(units_hit[name][key])} units")
    finally:
        game.close()


if __name__ == "__main__":
    main()
