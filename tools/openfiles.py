"""Which Battle.net cache files (maps, mods) StarCraft II has open now.

    openfiles.py [glob under the cache]   default: every file
"""
import glob
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import maplist  # noqa: E402
import openmap  # noqa: E402

out = subprocess.run(["tasklist", "/fi", "imagename eq SC2_x64.exe", "/fo", "csv", "/nh"],
                     capture_output=True, text=True).stdout
pids = [int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"SC2')]
pattern = sys.argv[1] if len(sys.argv) > 1 else "*.*"
files = [p for p in glob.glob(os.path.join(maplist.CACHE, "**", pattern), recursive=True)
         if os.path.isfile(p)]
print("game", pids, "files", len(files))
for pid in pids:
    t = time.monotonic()
    for path in openmap.open_by(pid, files):
        print(" ", os.path.basename(path), os.path.getsize(path))
    print("took", round(time.monotonic() - t, 1), "s")
