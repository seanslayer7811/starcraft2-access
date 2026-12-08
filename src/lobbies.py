"""The open lobbies, from sc2arcade.com's public API (no OCR).

The game's own lobby list comes from Blizzard's servers and is only drawn as
a picture. sc2arcade.com watches the same lobbies and lists them as data:
map, mode, host, players and open slots. Nothing about you is sent: only
which region to list (read from your StarCraft II Accounts folder).

The list is fetched on a background thread, so keys never wait for the
network; `entries()` gives the last list at once and asks for a newer one
when it is older than STALE seconds.
"""
import calendar
import glob
import json
import os
import re
import threading
import time
import urllib.request

from log import log

API = ("https://api.sc2arcade.com/lobbies/active?regionId={region}"
       "&includeMapInfo=true&includeSlots=true")
REGIONS = {1: "Americas", 2: "Europe", 3: "Korea", 5: "China"}
STALE = 20.0          # seconds before a list is fetched again
TIMEOUT = 10.0

ACCOUNTS = os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II", "Accounts")

_lock = threading.Lock()
_state = {"at": 0.0, "entries": None, "error": None, "busy": False, "region": None,
          "listeners": []}


def region():
    """The region of the account played most recently: its folder is
    "<region>-S2-<realm>-<id>". Americas when none is found."""
    found = glob.glob(os.path.join(ACCOUNTS, "*", "[0-9]-S2-*"))
    if not found:
        return 1
    newest = max(found, key=os.path.getmtime)
    try:
        return int(os.path.basename(newest).split("-", 1)[0])
    except ValueError:
        return 1


class Lobby:
    """One open lobby, said in a line."""

    def __init__(self, raw):
        m = raw.get("map") or {}
        self.id = raw.get("bnetRecordId")
        self.map = (m.get("name") or "Unknown map").strip()
        mod = raw.get("extMod") or raw.get("multiMod") or {}
        self.mod = (mod.get("name") or "").strip()
        self.mode = (raw.get("mapVariantMode") or "").strip()
        self.title = (raw.get("lobbyTitle") or "").strip()
        self.host = (raw.get("hostName") or "").strip()
        self.taken = int(raw.get("slotsHumansTaken") or 0)
        self.total = int(raw.get("slotsHumansTotal") or 0)
        self.created = _stamp(raw.get("createdAt"))
        self.players = [s.get("name") for s in raw.get("slots") or []
                        if s.get("kind") == "human" and s.get("name")]
        self.ai = sum(1 for s in raw.get("slots") or [] if s.get("kind") == "ai")

    @property
    def search(self):
        """What to type into the game's lobby filter to find it: the map's name."""
        return self.map

    def line(self):
        parts = [self.map + (f" with {self.mod}" if self.mod else "")]
        if self.mode:
            parts.append(_tidy_mode(self.mode))
        parts.append(f"{self.taken} of {self.total} players" if self.total
                     else f"{self.taken} players")
        if self.title and self.title.lower() != self.map.lower():
            parts.append(f"named {self.title}")
        if self.host:
            parts.append(f"host {self.host}")
        if self.created:
            parts.append(_age(self.created))
        return ", ".join(parts)

    def details(self):
        words = [self.line()]
        others = [p for p in self.players if p != self.host]
        if others:
            words.append("Also in it: " + ", ".join(others))
        if self.ai:
            words.append(f"{self.ai} A.I. player" + ("s" if self.ai > 1 else ""))
        open_slots = self.total - self.taken
        if open_slots > 0:
            words.append(f"{open_slots} open slot" + ("s" if open_slots > 1 else ""))
        return ". ".join(words)


def _stamp(text):
    if not text:
        return None
    try:   # "2026-12-07T11:07:15.692Z" is UTC
        return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def _age(created):
    """"open 3 minutes"."""
    minutes = max(0, int((time.time() - created) // 60))
    if minutes < 1:
        return "just opened"
    if minutes < 60:
        return f"open {minutes} minute" + ("s" if minutes > 1 else "")
    hours = minutes // 60
    return f"open {hours} hour" + ("s" if hours > 1 else "")


def _tidy_mode(mode):
    """"4vs4 Random" -> "4v4 Random"."""
    return re.sub(r"(\d)\s*vs\s*(\d)", r"\1v\2", mode, flags=re.I)


def _fetch():
    reg = region()
    url = API.format(region=reg)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "StarCraft2-Access",
                                                   "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        found = [Lobby(r) for r in raw if r.get("status", "open") == "open"]
        # Fullest first (the ones about to start), then the newest.
        found.sort(key=lambda l: (-(l.taken / l.total if l.total else 0), -(l.created or 0)))
        error = None
        log(f"LOBBIES {len(found)} open in region {reg}")
    except Exception as e:
        found, error = None, f"{type(e).__name__}: {e}"
        log(f"LOBBIES fetch failed: {error}")
    with _lock:
        _state.update(at=time.monotonic(), busy=False, region=reg, error=error)
        if found is not None:
            _state["entries"] = found
        listeners = list(_state["listeners"])
    for call in listeners:
        try:
            call()
        except Exception as e:
            log(f"LOBBIES listener failed: {e}")


def refresh(force=False):
    """Fetch a new list in the background, unless one is fresh or on its way."""
    with _lock:
        if _state["busy"]:
            return
        if not force and _state["entries"] is not None and \
                time.monotonic() - _state["at"] < STALE:
            return
        _state["busy"] = True
    threading.Thread(target=_fetch, name="lobbies", daemon=True).start()


def on_update(call):
    """call() runs (on the fetching thread) each time a fetch ends."""
    with _lock:
        _state["listeners"].append(call)


def entries():
    """The last list ([Lobby]) or None before the first one came in."""
    refresh()
    with _lock:
        return _state["entries"]


# ---- the most played arcade maps, for the Arcade tab's map chooser ----

MAPS_API = ("https://api.sc2arcade.com/maps?regionId={region}&limit=100"
            "&orderBy=popularity&type=arcade_map")
_maps = {"names": None, "busy": False, "at": 0.0}


def _fetch_maps():
    reg = region()
    try:
        req = urllib.request.Request(MAPS_API.format(region=reg),
                                     headers={"User-Agent": "StarCraft2-Access",
                                              "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        names, seen = [], set()
        for m in raw.get("results", []):
            name = (m.get("name") or "").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                names.append(name)
        log(f"ARCADE MAPS {len(names)} in region {reg}")
    except Exception as e:
        names = None
        log(f"ARCADE MAPS fetch failed: {type(e).__name__}: {e}")
    with _lock:
        _maps.update(busy=False, at=time.monotonic())
        if names:
            _maps["names"] = names


def arcade_maps():
    """The most played arcade maps, most played first, or None while the
    first list is on its way. Fetched again after an hour."""
    with _lock:
        names, busy, at = _maps["names"], _maps["busy"], _maps["at"]
        if not busy and (names is None and time.monotonic() - at > 15
                         or time.monotonic() - at > 3600):
            _maps["busy"] = True
            threading.Thread(target=_fetch_maps, name="arcademaps", daemon=True).start()
    return names


def status():
    """Words for the list's first row: how many, how old, or why there are none."""
    with _lock:
        found, error, busy, at, reg = (_state["entries"], _state["error"], _state["busy"],
                                       _state["at"], _state["region"])
    where = REGIONS.get(reg or region(), "your region")
    if found is None:
        if error:
            return f"Open lobbies could not be fetched: no connection to sc2arcade.com. Enter tries again"
        return "Open lobbies: fetching the list"
    age = int(time.monotonic() - at)
    when = "just now" if age < 5 else f"{age} seconds ago"
    if busy:
        when += ", updating"
    text = f"{len(found)} open lobbies in {where}, from sc2arcade.com, {when}. Enter refreshes"
    if error:
        text += ". The last update failed"
    return text
