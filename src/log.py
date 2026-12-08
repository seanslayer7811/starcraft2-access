"""Log file in %LOCALAPPDATA%\\StarCraft2 Access. The previous two runs are kept."""
import os
import threading
import time

LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "StarCraft2 Access")
LOG_PATH = os.path.join(LOG_DIR, "sc2-access.log")

_lock = threading.Lock()
_file = None


def use(name):
    """Log to <name>.log instead (call before the first log line)."""
    global LOG_PATH
    LOG_PATH = os.path.join(LOG_DIR, name + ".log")


def _open():
    global _file
    os.makedirs(LOG_DIR, exist_ok=True)
    prev = LOG_PATH.replace(".log", "-previous.log")
    prev2 = LOG_PATH.replace(".log", "-previous2.log")
    try:
        if os.path.exists(prev):
            os.replace(prev, prev2)
        if os.path.exists(LOG_PATH):
            os.replace(LOG_PATH, prev)
    except OSError:
        pass
    _file = open(LOG_PATH, "a", encoding="utf-8")


def log(message):
    with _lock:
        if _file is None:
            _open()
        now = time.time()
        stamp = time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now * 1000) % 1000:03d}"
        _file.write(f"{stamp} {message}\n")
        _file.flush()
