"""Does one memory scan find the camera and the drawn-things list in any game?
OFFLINE, the maps given (default two). Checks:
  camera: objects whose first qword is exe+CAM_TYPE; their +0x48 x, y vs the API's camera
  actors: the 32-byte header (0, 0x486920f000000000, 0x10013, 0) before the list;
          entries that are drawn objects, against the API's unit count
"""
import os
import struct
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memprobe as mp  # noqa: E402
import ptrscan as ps  # noqa: E402
import camprobe as cp  # noqa: E402
from actorowner import model_name  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

CAM_TYPE = 0x2d589f8
HEAD = struct.pack("<4Q", 0, 0x486920f000000000, 0x10013, 0)


def check(mapname):
    game = ps.start_game(mapname=mapname)
    try:
        h = mp.kernel32.OpenProcess(0x410, False, game.process.pid)
        lo, hi = ps.module_range(game.process.pid)
        cx, cy, _ = cp.move(game, 70, 70)
        obs, _ = game.request(observation=sc.RequestObservation())
        units = obs.observation.raw_data.units
        t = time.time()
        blobs = cp.snapshot(h)
        print(f"{mapname}: read {sum(len(b[1]) for b in blobs) / 1e9:.1f} GB in {time.time() - t:.1f} s")
        t = time.time()
        vt = lo + CAM_TYPE
        cams, heads = [], []
        for base, data, _ in blobs:
            a = np.frombuffer(data, dtype="<u8", count=len(data) // 8)
            cams += [base + int(k) * 8 for k in np.nonzero(a == vt)[0]]
            i = data.find(HEAD)
            while i != -1:
                heads.append(base + i + 32)
                i = data.find(HEAD, i + 8)
        print(f"  scan {time.time() - t:.1f} s; camera objects {len(cams)}, list headers {len(heads)}")
        for c in cams:
            x, y = struct.unpack("<ff", mp.read(h, c + 0x48, 8))
            print(f"   camera object {hex(c)}: {x:.2f},{y:.2f} (API {cx:.2f},{cy:.2f})")
        for start in heads:
            n, good, models = 0, 0, 0
            while n < 20000:
                v = struct.unpack("<Q", mp.read(h, start + n * 8, 8) or b"\0" * 8)[0]
                if not 0x10000 < v < 0x7FFFFFFFFFFF:
                    break
                if mp.read(h, v + 0x4c, 4) == struct.pack("<f", 1.0):
                    good += 1
                    if model_name(h, v + 0x40):
                        models += 1
                n += 1
            print(f"   list {hex(start)}: {n} entries, {good} drawn objects, {models} with a model; "
                  f"API units {len(units)}")
    finally:
        game.close()


if __name__ == "__main__":
    for m in sys.argv[1:] or ["10000 Feet", "Ashen Cradle"]:
        check(m)
