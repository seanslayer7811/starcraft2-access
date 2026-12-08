"""Blizzard's StarCraft II API (s2clientprotocol): start a game instance and talk to it.

The game is started from its Versions folder with -listen, which makes it
take requests on a local websocket and play offline (no Battle.net, no
ladder). This is the API Blizzard made for bots and research; the mod uses
it to start games against the built-in A.I., read what happens and send
the player's commands.
"""
import glob
import os
import socket
import subprocess
import tempfile
import time

# The protocol files were made with an old protoc; the pure-Python protobuf
# reads them whatever protobuf version is installed.
os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

import websocket  # noqa: E402
from s2clientprotocol import sc2api_pb2 as sc  # noqa: E402

GAME_DIR = r"C:\Program Files (x86)\StarCraft II"


def clean_env():
    """The environment for the game. The .exe (PyInstaller) points the DLL
    search at its own unpacked folder, which a started program inherits; the
    game then loads the wrong DLLs and closes. Undo that for the game."""
    import sys
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        bundle = getattr(sys, "_MEIPASS", "")
        env = {k: v for k, v in env.items() if not k.startswith(("_PYI", "_MEI", "PYINSTALLER"))
               and k not in ("TCL_LIBRARY", "TK_LIBRARY")}
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                      if not (bundle and p.startswith(bundle)))
    return env


class ApiError(Exception):
    pass


def newest_exe():
    """SC2_x64.exe of the newest Versions\\BaseNNNNN folder."""
    folders = glob.glob(os.path.join(GAME_DIR, "Versions", "Base*"))
    folders.sort(key=lambda f: int(os.path.basename(f)[4:] or 0))
    for folder in reversed(folders):
        exe = os.path.join(folder, "SC2_x64.exe")
        if os.path.exists(exe):
            return exe
    raise ApiError("StarCraft II's game files were not found in " + GAME_DIR)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Game:
    """One game instance started for the API, and the connection to it."""

    def __init__(self, fullscreen=True):
        self.port = free_port()
        self.temp = tempfile.mkdtemp(prefix="sc2access-")
        args = [newest_exe(), "-listen", "127.0.0.1", "-port", str(self.port),
                "-displayMode", "1" if fullscreen else "0",
                "-dataDir", GAME_DIR, "-tempDir", self.temp]
        self.process = subprocess.Popen(args, cwd=os.path.join(GAME_DIR, "Support64"), env=clean_env())
        self.ws = None

    def connect(self, timeout=120):
        """Wait for the game to answer (it takes a while to start)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.process.poll() is not None:
                raise ApiError("The game closed while starting")
            try:
                self.ws = websocket.create_connection(
                    f"ws://127.0.0.1:{self.port}/sc2api", timeout=120)
                return
            except (OSError, websocket.WebSocketException):
                time.sleep(1)
        raise ApiError("The game did not answer")

    def request(self, **fields):
        """Send one request (e.g. observation=sc.RequestObservation()) and
        return the matching part of the response."""
        req = sc.Request(**fields)
        self.ws.send_binary(req.SerializeToString())
        resp = sc.Response()
        resp.ParseFromString(self.ws.recv())
        if resp.error:
            raise ApiError("; ".join(resp.error))
        name = next(iter(fields))
        return getattr(resp, name), resp

    def close(self):
        try:
            if self.ws is not None:
                try:
                    self.request(quit=sc.RequestQuit())
                except Exception:
                    pass
                self.ws.close()
        finally:
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
