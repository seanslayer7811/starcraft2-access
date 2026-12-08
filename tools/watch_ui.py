"""Print the Client API's open screens whenever they change (Ctrl+C to stop).

    python tools/watch_ui.py [logfile]
"""
import json
import sys
import time
import urllib.request

out = open(sys.argv[1], "a", encoding="utf-8") if len(sys.argv) > 1 else sys.stdout
last = None
while True:
    try:
        with urllib.request.urlopen("http://127.0.0.1:6119/ui", timeout=1) as r:
            screens = json.load(r)["activeScreens"]
        now = [s.split("/")[0] for s in screens]
    except Exception as e:
        now = [f"error {type(e).__name__}"]
    if now != last:
        print(time.strftime("%H:%M:%S"), " ".join(now), file=out, flush=True)
        last = now
    time.sleep(0.1)
