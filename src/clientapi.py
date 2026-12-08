"""StarCraft II's own Client API on 127.0.0.1:6119.

Blizzard made it for streaming overlays. It runs inside the game with no
setup, and only answers on this computer.
  /ui    {"activeScreens": ["ScreenHome/ScreenHome", ...]}  (empty in a match)
  /game  {"isReplay": false, "displayTime": 0.0, "players": [...]}
"""
import http.client
import json

HOST, PORT = "127.0.0.1", 6119


class ClientApi:
    def __init__(self):
        self._conn = None

    def _get(self, path):
        for attempt in range(2):
            try:
                if self._conn is None:
                    self._conn = http.client.HTTPConnection(HOST, PORT, timeout=0.5)
                self._conn.request("GET", path)
                response = self._conn.getresponse()
                return json.loads(response.read())
            except (OSError, http.client.HTTPException, ValueError):
                if self._conn is not None:
                    self._conn.close()
                self._conn = None
        return None

    def screens(self):
        """Names of the open screens ("ScreenHome", ...), or None when the game
        does not answer."""
        data = self._get("/ui")
        if data is None:
            return None
        return [s.split("/")[0] for s in data.get("activeScreens", [])]

    def game(self):
        return self._get("/game")
