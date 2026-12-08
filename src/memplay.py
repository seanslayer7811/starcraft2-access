r"""The gameplay keys in the official StarCraft II, from its memory.

The menu reader starts this when a match begins (the game shows no menu
screens) and stops it after. Everything it says comes from memreader.py: what
the game draws for you, the clock, the top bar and the command card. What it
does in the game is done the way a player does it: clicks and the Standard
hotkeys (memmenus.py).

Keys, as in the other RTS mods (DoW Access):
  Ctrl+Page Down / Up      scanner category (Bases, Units, Buildings, Enemies,
                           Resources); a building you place is in Buildings at
                           once ("placed, worker on the way") until it starts
  Shift+Page Down / Up     subcategory
  Page Down / Up           the things in it, nearest to your main first
  Ctrl+Shift+R  resources and supply     Ctrl+Shift+T  game time
  Ctrl+Shift+U  your units               Ctrl+Shift+B  your buildings
  Ctrl+Shift+E  enemies seen             Ctrl+Shift+C  your army and where
  Ctrl+Shift+O  the scanner's pick again Ctrl+Shift+J  repeat
  Ctrl+Shift+K  where the camera is      Ctrl+Shift+S  the selected unit's panel
                                         (name, health, shields, energy, attributes)
  End                     the camera to the scanner's pick (a click on the
                           minimap), and the mouse onto it
  [ / ]                    left / right click on the pick (select it / order
                           the selected units there); with Shift: queued
  Enter                    a menu for the scanner's pick: your unit or building
                           (selects it; its command card with costs, keys and
                           tooltips, select all of its kind, information), an
                           enemy (attack it), a place (move, attack move, build
                           a town hall or gas, mine it)
  \                        the nearest worker's build menu
  In a menu: Down / Up, Home / End, Enter uses it, Escape closes it.
  After a button that needs a target: pick it with the scanner, Enter.
  Placing a building: Ctrl+Down / Up another spot, Enter builds, Escape stops.
  Chat is Shift+Enter while a match runs (plain Enter is the menu); then
  every key goes to the game until Enter sends or Escape closes the chat.
Points are said short: "B3", "in your main", "45 north-east".
What you select (a click, a group key, the game's own keys) is said when it
changes: "SCV, health 45 of 45", or "Group selected".

The map is recognised by its mineral fields (data/mapinfo.json, made from
the cached melee maps with tools/mapinfo.py): its name, playable area (for
the minimap) and start places.
"""
import json
import math
import os
import queue
import threading
import time

import gamedata as gd
import gamewin
import keyhook
import memreader as mr
import mouse
import paths
import scanner as scan
from log import log
from memmenus import CardMenus
from speech import speak

# The minimap: a square at the bottom left of the window, sized by the window's
# height (measured with tools/minimapcal.py in the game's own window).
# 2026-12-07: 3722x2093 and 1417x797 windows, 10000 Feet and Sand Canyon (a wide map:
# the map's longer side fills the square), exact to the pixel.
MINI_X = 0.1474            # middle, from the left edge, as a share of the height
MINI_Y = 0.1356            # middle, from the bottom edge, as a share of the height
MINI_SIDE = 0.2384         # side, as a share of the height
# Screen to ground around the camera (the camera looks down at an angle): a
# projective map from a screen spot, in window heights from the window's middle
# (u right, v down), to the ground point relative to the camera's point (x east,
# y north). Measured with tools/screencal.py (right-clicks with an SCV selected,
# the move orders' points), 3018x1697 and 1417x797 windows, within 0.02.
SCREEN_TO_GROUND = ((16.834205, -0.000782, -0.009549),
                    (4.4e-05, -20.301432, 0.005833),
                    (0.00038, 0.333538, 1.0))
# The part of the screen that shows the map (not the top bar or the console below).
SCREEN_V = (-0.40, 0.27)
VK_OPEN, VK_CLOSE = 0xDB, 0xDD


def _inverse3(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return ((( e * i - f * h) / det, -(b * i - c * h) / det, (b * f - c * e) / det),
            (-(d * i - f * g) / det, (a * i - c * g) / det, -(a * f - c * d) / det),
            (( d * h - e * g) / det, -(a * h - b * g) / det, (a * e - b * d) / det))


GROUND_TO_SCREEN = _inverse3(SCREEN_TO_GROUND)


def ground_to_screen(dx, dy):
    """(u, v) on the screen of the ground point (dx, dy) from the camera's point."""
    m = GROUND_TO_SCREEN
    x = m[0][0] * dx + m[0][1] * dy + m[0][2]
    y = m[1][0] * dx + m[1][1] * dy + m[1][2]
    w = m[2][0] * dx + m[2][1] * dy + m[2][2]
    return x / w, y / w


def load_maps():
    for path in (paths.resource("data", "mapinfo.json"), paths.data("mapinfo.json")):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    return {}

SELF, ALLY, NEUTRAL, ENEMY = mr.SELF, mr.ALLY, mr.NEUTRAL, mr.ENEMY
VISIBLE, SNAPSHOT = 1, 2
TICK = 0.5            # read the drawn things this often
SEARCH_EVERY = 4.0    # look for new heap areas this often
SEARCH_SOON = 1.0     # ... while a building you placed is not drawn yet
FULL_EVERY = 3.0      # a full search (all areas, 0.5 s) at most this often, when something went missing
FULL_PLANNED = 1.5    # ... and this often while a building you placed waits for its worker
MISSING_GRACE = 3.0  # seconds a thing of yours that went away is kept before it counts as lost
RESOURCES = ("MineralField", "Geyser")
VK_PRIOR, VK_NEXT, VK_END, VK_HOME = 0x21, 0x22, 0x23, 0x24
VK_UP, VK_DOWN, VK_RETURN, VK_ESCAPE, VK_BACKSLASH = 0x26, 0x28, 0x0D, 0x1B, 0xDC
MENU_KEYS = {VK_DOWN: "menu_next", VK_UP: "menu_prev", VK_HOME: "menu_first", VK_END: "menu_last",
             VK_RETURN: "menu_do", VK_ESCAPE: "menu_close"}
KEYS = {"R": "resources", "T": "time", "U": "units", "B": "buildings", "E": "enemies",
        "C": "army", "O": "information", "J": "repeat", "K": "camera", "S": "selection"}
SELECTION_EVERY = 0.15   # how often the selection panel is checked for a change
KEYS = {ord(k): v for k, v in KEYS.items()}


def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


class P:
    def __init__(self, x, y):
        self.x, self.y = x, y


class Unit:
    """A drawn thing in the shape the scanner knows (like the bot API's units)."""
    def __init__(self, t, display=VISIBLE):
        self.tag = t.tag
        self.pos = P(t.x, t.y)
        self.unit_type = t.kind           # the kind's internal name stands for the type
        self.alliance = t.owner
        self.display_type = display
        self.build_progress = 1.0
        self.orders = [None]              # not known: never "idle"
        self.mineral_contents = self.vespene_contents = 0


class MemMatch(CardMenus):
    SELF, NEUTRAL, ENEMY, VISIBLE = SELF, NEUTRAL, ENEMY, VISIBLE
    _P = P

    def __init__(self, pid, hwnd):
        self._menus_init()
        self.chatting = False
        self.mem = mr.GameMemory(pid)
        self.hwnd = hwnd
        self.kinds = self.mem.kinds
        self.commands = queue.Queue()
        self.running = False
        self.units = []
        self.by_tag = {}
        self.remembered = {}      # enemy buildings: tag -> Unit as last shown
        self.known = {}           # your things: tag -> kind (for ready / lost)
        self.enemy_kinds = set()
        self.enemy_at_base = 0.0
        self.blocked = False
        self.planned = []         # buildings you placed whose worker is on the way (Units)
        self.missing = {}         # your things that went away a moment ago: tag -> (Unit, since)
        self.constructing = set() # tags of your buildings started in this match, not finished yet
        self.last_mine = {}
        self.want_full = False
        self.full_done = 0.0      # when the last full search ended
        self.last_full = 0.0      # when it started
        self.home = None
        self.middle = None
        self.maps = load_maps()
        self.map_name = ""
        self.area = None
        self.starts = []
        self.all_starts = []
        self.bases = []
        self.explored = set()     # (x // 8, y // 8) cells your things have been near
        self.scanner = scan.Scanner(self)
        self.last_said = ""
        self.first = True
        self.loop0 = None
        self.last_search = 0.0
        self.searching = False
        self.sel_key = None

    # ---- names (the scanner and words use these)

    def name(self, kind):
        return gd.spoken(kind) if kind else "something"

    def raw_name(self, kind):
        return kind or ""

    def is_structure(self, kind):
        return bool(self.kinds.get(kind, (False, ""))[0])

    def mine(self, done=True):
        return [u for u in self.units if u.alliance == SELF]

    def unit_by_tag(self, tag):
        return self.by_tag.get(tag)

    # ---- running

    def start(self):
        self.running = True
        threading.Thread(target=self._run, name="memplay", daemon=True).start()

    def stop(self):
        self.running = False
        self.commands.put(None)

    def on_key(self, vk, ctrl, shift, alt):
        """From the menu reader's keyboard hook: True to keep the key from the game."""
        if not self.running or alt:
            return False
        command = None
        plain = not ctrl and not shift
        if self.chatting:                   # the game's chat box: every key is typing
            if vk in (VK_RETURN, VK_ESCAPE):
                self.chatting = False       # Enter sends, Escape closes; the game has both
            return False
        if vk == VK_RETURN and not plain:
            self.chatting = True            # Shift+Enter (or Ctrl+Enter) opens the chat box
            return False
        if self.menu is not None and plain and vk in MENU_KEYS:
            command = MENU_KEYS[vk]
        elif self.placing is not None and ctrl and not shift and vk in (VK_DOWN, VK_UP):
            command = "spot_next" if vk == VK_DOWN else "spot_prev"
        elif (self.placing is not None or self.pending is not None) and plain and vk == VK_ESCAPE:
            command = "cancel"
        elif plain and vk == VK_RETURN:
            command = "pick_menu"
        elif plain and vk == VK_BACKSLASH:
            command = "build_menu"
        elif vk in (VK_NEXT, VK_PRIOR):
            down = vk == VK_NEXT
            if ctrl and not shift:
                command = "category_next" if down else "category_prev"
            elif shift and not ctrl:
                command = "sub_next" if down else "sub_prev"
            elif not ctrl and not shift:
                command = "item_next" if down else "item_prev"
        elif vk in (VK_HOME, VK_END) and ctrl and not shift:
            command = "item_first" if vk == VK_HOME else "item_last"
        elif vk == VK_END and not ctrl and not shift:
            command = "look"
        elif vk in (VK_OPEN, VK_CLOSE) and not ctrl:
            command = ("click_left" if vk == VK_OPEN else "click_right") + ("_queued" if shift else "")
        elif ctrl and shift and vk in KEYS:
            command = KEYS[vk]
        if command:
            self.commands.put(command)
            return True
        return False

    def run_now(self, command):
        """Run a command on this thread (tests)."""
        getattr(self, "do_" + command)()

    def _run(self):
        log(f"MEMPLAY start, game build {self.mem.build}")
        if self.mem.build and self.mem.build != mr.BUILD:
            self.say("StarCraft 2 was updated since the gameplay keys were made. "
                     "They may read wrong things until StarCraft 2 Access is updated.", interrupt=False)
        try:
            self.mem.search(again=True)
            self.last_search = time.monotonic()
        except Exception as e:
            log(f"MEMPLAY first search failed: {e}")
        next_look = next_sel = 0.0
        while self.running:
            now = time.monotonic()
            if now >= next_sel:
                next_sel = now + SELECTION_EVERY
                try:
                    self._watch_selection()
                except Exception as e:
                    log(f"MEMPLAY selection: {e}")
            if now >= next_look:
                next_look = now + TICK
                try:
                    self._update()
                except Exception as e:
                    import traceback
                    log(f"MEMPLAY update: {e}\n{traceback.format_exc()}")
                every = SEARCH_SOON if self.planned else SEARCH_EVERY
                full = ((self.want_full and now - self.last_full > FULL_EVERY)
                        or (self.planned and now - self.last_full > FULL_PLANNED))
                if (full or now - self.last_search > every) and not self.searching:
                    self.last_search = now
                    if full:
                        self.want_full = False
                        self.last_full = now
                    self.searching = True
                    threading.Thread(target=self._search, args=(full,), daemon=True).start()
            try:
                command = self.commands.get(timeout=max(0.01, min(next_look, next_sel) - time.monotonic()))
            except queue.Empty:
                continue
            if command is None:
                break
            log(f"MEMPLAY KEY {command}")
            try:
                getattr(self, "do_" + command)()
            except Exception as e:
                import traceback
                log(f"MEMPLAY ERROR {command}: {e}\n{traceback.format_exc()}")
                self.say("Something went wrong; it is in the log")
        self.mem.close()
        log("MEMPLAY stop")

    def _search(self, full=False):
        try:
            self.mem.search(again=full)
            if full:
                self.full_done = time.monotonic()
        except Exception as e:
            log(f"MEMPLAY search: {e}")
        finally:
            self.searching = False

    # ---- the selected unit's panel

    @staticmethod
    def selection_words(sel, full=False):
        """Words for memreader.selection(): "SCV, health 45 of 45"."""
        if sel is None:
            return "The selection panel is not found"
        if not sel:
            return "Nothing selected"
        if sel.get("group"):
            return "Group selected"
        parts = [sel.get("name") or "Selected"]
        for what in ("health", "shields", "energy"):
            v = sel.get(what)
            if v and "/" in v:
                now, most = (x.strip() for x in v.split("/", 1))
                parts.append(f"{what} {now} of {most}")
        if full and sel.get("attributes"):
            parts.append(sel["attributes"].replace(" - ", ", "))
        return ", ".join(parts)

    def _watch_selection(self):
        """Say what is selected when it changes (a click, a group key, the game's own keys)."""
        sel = self.mem.selection()
        if sel is None:
            return
        key = "group" if sel.get("group") else sel.get("name", "")
        if self.first or self.sel_key is None:
            self.sel_key = key                 # what was selected when the keys started: not said
            return
        if key != self.sel_key:
            self.sel_key = key
            if key:
                self.say(self.selection_words(sel))

    def do_selection(self):
        self.say(self.selection_words(self.mem.selection(), full=True))

    def say(self, text, interrupt=True):
        if text:
            self.last_said = text
            log(f"MEMPLAY SAY {text}")
            speak(text, interrupt=interrupt)

    # ---- what changed

    def _update(self):
        if not self.mem.alive():
            self.running = False
            return
        loop = self.mem.loop()
        if self.loop0 is not None and loop + 50 < self.loop0:
            self._new_match()
        self.loop0 = loop
        things = self.mem.things()
        if not things:
            return
        units, shown_enemy = [], []
        for t in things:
            if t.owner == SELF and not t.shown:
                continue                  # not drawn: inside a gas building, a bunker, a transport
            u = Unit(t)
            units.append(u)
            if t.owner == ENEMY:
                shown_enemy.append(u)
            if t.owner == SELF:
                self.explored.add((int(t.x) // 8, int(t.y) // 8))
        # Enemy buildings stay where they were last shown, as the game draws them,
        # until your units see the place again without them.
        for u in shown_enemy:
            if self.is_structure(u.unit_type):
                self.remembered[u.tag] = u
        shown_tags = {u.tag for u in shown_enemy}
        mine = [u for u in units if u.alliance == SELF]
        for tag, u in list(self.remembered.items()):
            if tag in shown_tags:
                continue
            if any(dist(m.pos, u.pos) < 7 for m in mine):
                del self.remembered[tag]          # seen again: not there any more
            else:
                u.display_type = SNAPSHOT
                units.append(u)
        # Buildings you placed are listed at once, until the game draws them
        # (the worker got there) or a while has gone by without it.
        now = time.monotonic()
        self.planned = [p for p in self.planned if now < p.until and not any(
            m.unit_type == p.unit_type and dist(m.pos, p.pos) < 2.5 for m in mine)]
        units.extend(self.planned)
        self.units = units
        self.by_tag = {u.tag: u for u in units}
        if self.first:
            self._first_look()
            self.last_mine = {u.tag: u for u in mine}
            return
        self._news(mine, shown_enemy)
        if self.missing:                          # still listed while the mod looks for them
            kept = [u for u, _ in self.missing.values()]
            self.units = self.units + kept
            self.by_tag.update((u.tag, u) for u in kept)

    def _new_match(self):
        """The clock went back: another match. Everything is found again."""
        log("MEMPLAY new match")
        self.mem.forget()
        self.mem.search(again=True)
        self.remembered.clear()
        self.known.clear()
        self.enemy_kinds.clear()
        self.explored.clear()
        self.bases, self.starts, self.all_starts = [], [], []
        self.home = self.middle = None
        self.blocked = False
        self.planned = []
        self.missing.clear()
        self.constructing.clear()
        self.last_mine = {}
        self.first = True
        self.sel_key = None
        self.scanner = scan.Scanner(self)

    def _first_look(self):
        halls = [u for u in self.mine() if u.unit_type in gd.TOWNHALLS]
        resources = [u for u in self.units if u.alliance == NEUTRAL and u.unit_type
                     and any(r in u.unit_type for r in RESOURCES)]
        if not halls or len(resources) < 8:
            return                                # the match is still loading
        self.first = False
        self.home = P(halls[0].pos.x, halls[0].pos.y)
        xs = [u.pos.x for u in resources]
        ys = [u.pos.y for u in resources]
        self.middle = P((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        self.map_name, info = self._which_map(resources)
        saved = [P(x, y) for x, y in info["starts"]] if info else []
        known_start = any(dist(s, self.home) <= 10 for s in saved)
        if info:
            x0, y0, x1, y1 = info["area"]
            self.area = (x0, y0, x1, y1)
            self.middle = P((x0 + x1) / 2, (y0 + y1) / 2)
        else:
            self.area = (min(xs) - 10, min(ys) - 10, max(xs) + 10, max(ys) + 10)
        if known_start:
            self.all_starts = saved
            self.starts = [s for s in saved if dist(s, self.home) > 10]
        else:                       # starts not saved for this home: the enemy is across the middle
            mirror = P(2 * self.middle.x - self.home.x, 2 * self.middle.y - self.home.y)
            self.starts = [mirror]
            self.all_starts = [self.home, mirror]
        self.bases = scan.find_bases([(u.unit_type, u.pos) for u in resources], None,
                                     self.all_starts + [self.home])
        if not known_start:
            enemy = min(self.bases, key=lambda b: dist(b.spot, self.starts[0]), default=None)
            if enemy is not None and dist(enemy.spot, self.starts[0]) < 20:
                self.starts = [P(enemy.spot.x, enemy.spot.y)]
                self.all_starts = [self.home] + self.starts
            else:
                self.starts, self.all_starts = [], [self.home]
        scan.number_bases(self.bases, self.home, self.all_starts)
        for u in self.mine():
            self.known[u.tag] = u.unit_type
        race = self.kinds.get(halls[0].unit_type, (True, ""))[1] or "Terran"
        self.race = race
        side = self.compass_of(self.home, self.middle)
        text = f"Game on {self.map_name}." if self.map_name else "Game started."
        text += f" You are {race}, your base is in the {side}. {len(self.bases)} bases."
        if len(self.starts) == 1:
            text += f" The enemy starts in the {self.compass_of(self.starts[0], self.middle)}."
        elif self.starts:
            text += f" The enemy starts in one of {len(self.starts)} places."
        log("MEMPLAY START " + text + " BASES " + "; ".join(
            f"B{b.number} {b.spot.x:.1f},{b.spot.y:.1f} m{len(b.minerals)} g{len(b.geysers)}" for b in self.bases))
        self.say(text, interrupt=False)

    def _which_map(self, resources):
        """(name, info) of the map whose mineral fields are where these are, or ("", None)."""
        here = {f"{u.pos.x:.1f},{u.pos.y:.1f}" for u in resources if "MineralField" in u.unit_type}
        best, best_n = None, 0
        for name, info in self.maps.items():
            theirs = {f"{x:.1f},{y:.1f}" for x, y in info["minerals"]}
            n = len(here & theirs)
            if n > best_n:
                best, best_n = name, n
        if best and best_n >= 0.8 * len(here):
            log(f"MEMPLAY map {best}: {best_n} of {len(here)} mineral fields match")
            return self.maps[best]["name"] or best, self.maps[best]
        log(f"MEMPLAY map not recognised ({best}: {best_n} of {len(here)})")
        return "", None

    def _news(self, mine, shown_enemy):
        """What changed. The game draws a thing anew now and then: a building
        when it is finished, a worker coming out of a gas building. So a thing
        that goes away is kept for a moment (MISSING_GRACE, and until a full
        search has looked for it); one of the same kind showing up where it
        was is the same thing ("finished" for a building being made)."""
        news = []
        now = time.monotonic()
        tags = {u.tag for u in mine}
        made, finished = {}, {}
        for tag, kind in list(self.known.items()):   # first what went away: its new drawing may be here
            if tag not in tags:
                del self.known[tag]
                old = self.last_mine.get(tag)
                if old is not None:
                    self.missing[tag] = (old, now)
                    if self.is_structure(kind):
                        self.want_full = True        # look everywhere for it now
        for u in mine:
            if u.tag in self.known:
                continue
            self.known[u.tag] = u.unit_type
            reach = 1.5 if self.is_structure(u.unit_type) else 5.0
            old = next((t for t, (m, _) in self.missing.items()
                        if m.unit_type == u.unit_type and dist(m.pos, u.pos) < reach), None)
            if old is not None:
                del self.missing[old]
                if old in self.constructing:         # drawn anew when it was finished
                    self.constructing.discard(old)
                    finished[u.unit_type] = finished.get(u.unit_type, 0) + 1
                continue
            if self.is_structure(u.unit_type):
                self.constructing.add(u.tag)
            log(f"MEMPLAY new {u.unit_type} {u.tag:#x} at {u.pos.x:.1f},{u.pos.y:.1f}; missing "
                f"{[(m.unit_type, round(m.pos.x, 1), round(m.pos.y, 1)) for m, _ in self.missing.values()]}")
            if u.unit_type not in gd.QUIET:
                made[u.unit_type] = made.get(u.unit_type, 0) + 1
        lost = {}
        for tag, (u, since) in list(self.missing.items()):
            if now - since > 2.0:
                self.want_full = True
            searched = self.full_done > since + 0.2
            if (now - since > MISSING_GRACE and searched) or now - since > 3 * MISSING_GRACE:
                del self.missing[tag]
                self.constructing.discard(tag)
                kind = u.unit_type
                if kind not in gd.QUIET and kind not in gd.WORKERS:
                    lost[kind] = lost.get(kind, 0) + 1
        self.last_mine = {u.tag: u for u in mine}
        for kind, n in made.items():
            news.append(f"{gd.count(n, self.name(kind))} {'started' if self.is_structure(kind) else 'ready'}")
        for kind, n in finished.items():
            news.append(f"{gd.count(n, self.name(kind))} finished")
        for kind, n in lost.items():
            news.append(f"{gd.count(n, self.name(kind))} lost")
        new_kinds = {}
        near = []
        for u in shown_enemy:
            if u.unit_type not in self.enemy_kinds and u.unit_type not in gd.QUIET:
                self.enemy_kinds.add(u.unit_type)
                new_kinds.setdefault(u.unit_type, []).append(u)
            if (self.home and dist(u.pos, self.home) < 25 and not self.is_structure(u.unit_type)
                    and u.unit_type not in gd.WORKERS):
                near.append(u)
        for kind, seen in new_kinds.items():
            news.append(f"Enemy {self.name(kind)} spotted {self.place_words(seen[0].pos)}")
        if near and now - self.enemy_at_base > 20:
            self.enemy_at_base = now
            news.insert(0, f"Enemies at your base: {len(near)}")
        supply = self._supply()
        if supply:
            used, cap = supply
            if cap < 200 and used >= cap and not self.blocked:
                self.blocked = True
                news.append("Supply blocked")
            elif used < cap:
                self.blocked = False
        if news:
            log("MEMPLAY NEWS " + " | ".join(news))
            self.say(". ".join(news), interrupt=False)

    def _supply(self):
        bar = self.mem.top_bar()
        if not bar or not bar[4] or "/" not in bar[4]:
            return None
        try:
            used, cap = bar[4].split("/")
            return int(used), int(cap)
        except ValueError:
            return None

    # ---- words (as in play.py)

    def compass_of(self, pos, ref):
        dx, dy = pos.x - ref.x, pos.y - ref.y
        return gd.COMPASS[int(((math.degrees(math.atan2(dy, dx)) + 22.5) % 360) // 45)]

    def where(self, pos):
        if self.home is not None and dist(pos, self.home) < 16:
            return "in your main base"
        for start in self.starts:
            if dist(pos, start) < 16:
                return "at the enemy's main base"
        ref = self.home or self.middle or pos
        far = dist(pos, ref)
        how = "close " if far < 35 else "far " if far > 90 else ""
        return f"{how}{self.compass_of(pos, ref)} of your base"

    def base_at(self, pos, reach=12):
        near = [b for b in self.bases if dist(b.spot, pos) < reach]
        return min(near, key=lambda b: dist(b.spot, pos)) if near else None

    def visible_at(self, pos):
        """2: your things are near now, 1: they have been, 0: never."""
        if any(dist(u.pos, pos) < 12 for u in self.mine()):
            return 2
        return 1 if (int(pos.x) // 8, int(pos.y) // 8) in self.explored else 0

    def hall_at(self, pos, reach=4):
        for u in self.units:
            if u.alliance in (SELF, ENEMY) and u.unit_type in gd.TOWNHALLS and dist(u.pos, pos) < reach:
                return u
        return None

    def base_words(self, base):
        words = f"B{base.number}"
        hall = self.hall_at(base.spot, reach=6)
        if hall is not None and hall.alliance == SELF:
            words += " yours"
        elif hall is not None:
            words += " enemy" + ("" if hall.display_type == VISIBLE else ", last seen")
        else:
            seen = self.visible_at(base.spot)
            words += " empty" if seen == 2 else " empty when last seen" if seen == 1 else " not seen"
        if base.start and base.number != 1:
            words += ", a start"
        if base.rich:
            words += ", rich"
        return words

    def place_words(self, pos, near_base=True):
        if self.home is None:
            return ""
        if near_base:
            base = self.base_at(pos)
            if base is not None:
                return "in your main" if base.number == 1 else f"at B{base.number}"
        d = dist(pos, self.home)
        if d < 3:
            return "at your main"
        return f"{int(round(d))} {self.compass_of(pos, self.home)}"

    def describe(self, u):
        if getattr(u, "planned", False):
            return f"{self.name(u.unit_type)}, placed, worker on the way"
        return self.name(u.unit_type)

    def add_planned(self, kind, pos):
        """A building you placed: listed at once (a negative tag: no drawn thing)."""
        self._planned_n = getattr(self, "_planned_n", 0) + 1
        u = Unit(mr.Thing(-self._planned_n, pos.x, pos.y, 0.0, "", kind, SELF))
        u.planned = True
        u.build_progress = 0.0
        u.until = time.monotonic() + 90           # a worker crosses the map in less
        self.planned.append(u)
        self.units = self.units + [u]
        self.by_tag[u.tag] = u
        self.last_search = 0.0                    # look for the new building often from now

    def building_at(self, pos, reach):
        for u in self.units:
            if u.alliance in (SELF, ENEMY) and self.is_structure(u.unit_type) and dist(u.pos, pos) < reach:
                return u
        return None

    def neutral_at(self, pos):
        return None               # how much is left is not read

    # ---- keys

    def do_category_next(self):
        self.say(self.scanner.move_category(1))

    def do_category_prev(self):
        self.say(self.scanner.move_category(-1))

    def do_sub_next(self):
        self.say(self.scanner.move_sub(1))

    def do_sub_prev(self):
        self.say(self.scanner.move_sub(-1))

    def do_item_next(self):
        self.say(self.scanner.move_item(1))

    def do_item_prev(self):
        self.say(self.scanner.move_item(-1))

    def do_item_first(self):
        self.say(self.scanner.jump(False))

    def do_item_last(self):
        self.say(self.scanner.jump(True))

    def do_repeat(self):
        self.say(self.last_said or "Nothing said yet")

    def do_resources(self):
        bar = self.mem.top_bar()
        if not bar and not self.searching:
            self.mem.search()                  # the labels may be new: look once more
            bar = self.mem.top_bar()
        if not bar:
            self.say("Minerals and supply are not readable now")
            return
        words = f"{bar[0]} minerals, {bar[1]} gas, supply {bar[4].replace('/', ' of ')}"
        if self.blocked:
            words += ", blocked"
        self.say(words)

    def do_time(self):
        seconds = self.mem.seconds()
        self.say(f"{seconds // 60} minutes {seconds % 60} seconds")

    def _count_words(self, units):
        kinds = {}
        for u in units:
            kinds[u.unit_type] = kinds.get(u.unit_type, 0) + 1
        return [gd.count(n, self.name(k)) for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])]

    def do_units(self):
        units = [u for u in self.mine() if not self.is_structure(u.unit_type) and u.unit_type not in gd.QUIET]
        words = self._count_words(units)
        larva = sum(1 for u in self.mine() if u.unit_type == "Larva")
        if larva:
            words.append(f"{larva} larva")
        self.say(", ".join(words) or "No units")

    def do_buildings(self):
        self.say(", ".join(self._count_words([u for u in self.mine() if self.is_structure(u.unit_type)
                                               and u.unit_type not in gd.QUIET])) or "No buildings")

    def do_enemies(self):
        groups = {}
        for u in self.units:
            if u.alliance == ENEMY and u.unit_type not in gd.QUIET:
                key = (u.unit_type, self.where(u.pos), u.display_type == VISIBLE)
                groups[key] = groups.get(key, 0) + 1
        seen = [f"{gd.count(n, self.name(k))} {place}" for (k, place, vis), n in groups.items() if vis]
        last = [f"{gd.count(n, self.name(k))} {place}" for (k, place, vis), n in groups.items() if not vis]
        words = []
        if seen:
            words.append("In sight: " + ", ".join(seen))
        if last:
            words.append("Last seen: " + ", ".join(last))
        self.say(". ".join(words) or "No enemies seen")

    def do_army(self):
        army = [u for u in self.mine() if not self.is_structure(u.unit_type) and u.unit_type not in gd.NOT_ARMY]
        if not army:
            self.say("No army")
            return
        mid = P(sum(u.pos.x for u in army) / len(army), sum(u.pos.y for u in army) / len(army))
        self.say(f"Army {self.where(mid)}: {', '.join(self._count_words(army))}")

    def do_information(self):
        r = self.scanner.refresh_pick()
        if r is None:
            self.say("Nothing picked")
            return
        words = r.words
        if r.unit is not None:
            owner = {SELF: "yours", ENEMY: "enemy", NEUTRAL: "neutral"}.get(r.unit.alliance, "allied")
            words = f"{words}, {owner}" + (", last seen there" if r.unit.display_type != VISIBLE else "")
        self.say(f"{words}, {self.place_words(r.pos)}")

    # ---- the camera and the mouse (clicks, as a sighted player's)

    def minimap_point(self, pos):
        """Where `pos` is on the minimap, in screen pixels, or None."""
        if not self.hwnd or not self.area or not MINI_SIDE:
            return None
        left, top, w, h = gamewin.client_rect(self.hwnd)
        x0, y0, x1, y1 = self.area
        scale = MINI_SIDE * h / max(x1 - x0, y1 - y0)
        cx, cy = left + MINI_X * h, top + h - MINI_Y * h
        return cx + (pos.x - (x0 + x1) / 2) * scale, cy - (pos.y - (y0 + y1) / 2) * scale

    def screen_point(self, pos):
        """Where the ground point `pos` shows on the screen (pixels), or None
        when it is not in the part of the screen that shows the map."""
        cam = self.mem.camera()
        if cam is None or not self.hwnd:
            return None
        left, top, w, h = gamewin.client_rect(self.hwnd)
        u, v = ground_to_screen(pos.x - cam[0], pos.y - cam[1])
        if not (SCREEN_V[0] <= v <= SCREEN_V[1]) or abs(u) > w / (2 * h) - 0.03:
            return None
        return left + w / 2 + u * h, top + h / 2 + v * h

    def _camera_to(self, pos):
        """Click the minimap at `pos` and wait (half a second at most) for the
        camera to move; once more if it did not (a click that only brought the
        window forward)."""
        spot = self.minimap_point(pos)
        if spot is None:
            return False
        for _ in range(2):
            before = self.mem.camera()
            mouse.tap(*spot)
            end = time.monotonic() + 0.5
            while time.monotonic() < end:
                cam = self.mem.camera()
                if cam and (math.hypot(cam[0] - pos.x, cam[1] - pos.y) < 2 or
                            before and math.hypot(cam[0] - before[0], cam[1] - before[1]) > 0.5):
                    self._camera_still()   # it glides the last bit: a click now would miss
                    return True
                time.sleep(0.03)
        return True

    def _camera_still(self, wait=0.4):
        """Until the camera stops moving (or `wait` seconds)."""
        end = time.monotonic() + wait
        last = self.mem.camera()
        while time.monotonic() < end:
            time.sleep(0.03)
            cam = self.mem.camera()
            if cam == last:
                return
            last = cam

    def _pick_place(self):
        r = self.scanner.refresh_pick()
        if r is None:
            return None
        if r.unit is not None:          # where it is this moment, not at the last refresh
            now = self.mem.where_now(r.unit.tag)
            if now is not None:
                return P(*now)
        return r.pos

    def do_look(self):
        pos = self._pick_place()
        if pos is None:
            self.say("Nothing picked")
            return
        if not self._camera_to(pos):
            self.say("The minimap is not known for this window")
            return
        spot = self.screen_point(pos)
        if spot is not None:
            mouse.move(*spot)

    def _click(self, right, queued=False):
        pos = self._pick_place()
        if pos is None:
            self.say("Nothing picked")
            return
        spot = self.screen_point(pos)
        if spot is None:                       # not on the screen: the camera goes there first
            if not self._camera_to(pos):
                self.say("The minimap is not known for this window")
                return
            spot = self.screen_point(pos)
            if spot is None:
                self.say("Could not bring it on the screen")
                return
        x, y = spot
        if queued and not keyhook.is_down(keyhook.VK_SHIFT):
            log("MEMPLAY queued click without Shift held: a plain click")
        mouse.tap(x, y, right=right)     # Shift, if you hold it, makes the game queue the order

    def do_click_left(self):
        self._click(False)

    def do_click_right(self):
        self._click(True)

    def do_click_left_queued(self):
        self._click(False, True)    # Shift is held by you: the game queues it

    def do_click_right_queued(self):
        self._click(True, True)

    def do_camera(self):
        cam = self.mem.camera()
        if cam is None:
            self.say("Camera not found yet")
            return
        self.say(f"Camera {self.place_words(P(*cam))}")
