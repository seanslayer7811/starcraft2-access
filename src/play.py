"""StarCraft2 Access: play a game against the A.I. with speech.

Run play.cmd. It asks (in its console window, read by NVDA) for your race,
the A.I.'s race and difficulty and the map, remembers your answers, starts
StarCraft II through Blizzard's API and joins you to the game. You play in
the game window as usual; this program tells you what happens and gives you
keys for the things that need the mouse (see README, "Playing a game").

The API shows only what you can see: enemies in the fog are not reported.
"""
import json
import math
import os
import ctypes
import queue
import sys
import time

import sc2api  # first: it sets the protobuf mode the protocol files need
from s2clientprotocol import common_pb2 as common
from s2clientprotocol import data_pb2
from s2clientprotocol import error_pb2
from s2clientprotocol import query_pb2
from s2clientprotocol import raw_pb2
from s2clientprotocol import sc2api_pb2 as sc
from s2clientprotocol import spatial_pb2

import log as logmod

logmod.use("play")

import gamedata as gd  # noqa: E402
import paths  # noqa: E402
import gamewin  # noqa: E402
import keyhook  # noqa: E402
import maplist  # noqa: E402
import mouse  # noqa: E402
import scanner as scan  # noqa: E402
from log import log  # noqa: E402
from speech import speak  # noqa: E402

SETTINGS = paths.data("play.json")

RACES = ["Terran", "Zerg", "Protoss", "Random"]
RACE_ENUM = {"Terran": common.Terran, "Zerg": common.Zerg, "Protoss": common.Protoss,
             "Random": common.Random}
RACE_NAME = {common.Terran: "Terran", common.Zerg: "Zerg", common.Protoss: "Protoss"}
DIFFICULTIES = ["VeryEasy", "Easy", "Medium", "MediumHard", "Hard", "Harder", "VeryHard",
                "CheatVision", "CheatMoney", "CheatInsane"]

SELF, NEUTRAL, ENEMY = raw_pb2.Self, raw_pb2.Neutral, raw_pb2.Enemy
VISIBLE = raw_pb2.Visible
SUCCESS = error_pb2.Success

# Generic orders every unit understands.
ATTACK, MOVE, GATHER, SMART = 3674, 16, 3666, 1

LOOP_SECONDS = 1 / 22.4   # game loops per second at Faster speed
TICK = 0.25

VK = {name: code for name, code in (("UP", 0x26), ("DOWN", 0x28), ("LEFT", 0x25),
                                    ("RIGHT", 0x27), ("RETURN", 0x0D), ("ESCAPE", 0x1B),
                                    ("HOME", 0x24), ("END", 0x23), ("PRIOR", 0x21),
                                    ("NEXT", 0x22), ("OPEN", 0xDB), ("CLOSE", 0xDD),
                                    ("BACKSLASH", 0xDC))}
# The feature layer is only used to click (select) units: small and cheap.
FEATURE = 64
FEATURE_WIDTH = 24.0        # world units across the feature screen
TARGET_UNIT, TARGET_POINT_OR_UNIT = 3, 4
# Where the point the camera was moved to shows on the screen, as a share of
# the game window (measured in a match: the camera looks down at an angle).
SCREEN_X, SCREEN_Y = 0.5, 0.53
NEEDS_TARGET = (2, 3, 4)    # Point, Unit, PointOrUnit
# Orders everyone has; not listed in a unit's menu (they have their own entries).
PLAIN_ORDERS = {1, 3674, 23, 16, 3794, 3665, 4, 3793, 18, 17, 3666, 3667}
# Ctrl+Shift+letter. A, D, M, Q and S belong to the menu reader.
KEYS = {
    "R": "resources", "T": "time", "U": "units", "B": "buildings", "E": "enemies",
    "I": "idle", "L": "mine", "W": "worker", "N": "supply", "G": "gas", "F": "quick_build",
    "P": "train_menu", "K": "attack", "H": "home", "C": "army", "J": "repeat",
    "O": "information", "V": "selection",
}
KEYS = {ord(letter): command for letter, command in KEYS.items()}


# ---------------------------------------------------------------- setup

def ask(question, options, default):
    """Ask in the console; Enter keeps the default. Returns the chosen option."""
    print()
    print(question)
    for n, option in enumerate(options, 1):
        print(f"  {n}. {option}")
    while True:
        answer = input(f"Number, or Enter for {default}: ").strip()
        if not answer:
            return default
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        matches = [o for o in options if o.lower().startswith(answer.lower())]
        if len(matches) == 1:
            return matches[0]
        print("Type one of the numbers.")


def setup():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            last = json.load(f)
    except (OSError, ValueError):
        last = {}
    if "--again" in sys.argv and last.get("map"):
        # The same game as last time, without the questions.
        maps = dict(maplist.melee_maps())
        if last["map"] in maps:
            return dict(last, map_path=maps[last["map"]])
        if FROM_MENUS:
            log(f"map not found: {last['map']!r}")
            sys.exit(1)
    print("StarCraft 2 Access: a game against the A.I.")
    print("Looking for maps in the Battle.net cache...")
    maps = maplist.melee_maps()
    if not maps:
        print("No melee maps were found. Play or watch a game on Battle.net once to get some.")
        input("Enter to close.")
        sys.exit(1)
    names = [name for name, _ in maps]
    race = ask("Your race:", RACES, last.get("race", "Terran"))
    enemy = ask("The A.I.'s race:", RACES, last.get("enemy", "Random"))
    difficulty = ask("The A.I.'s difficulty:", DIFFICULTIES, last.get("difficulty", "Easy"))
    default_map = last.get("map") if last.get("map") in names else names[0]
    map_name = ask("The map:", names, default_map)
    choice = {"race": race, "enemy": enemy, "difficulty": difficulty, "map": map_name}
    if last.get("versus_difficulty"):
        choice["versus_difficulty"] = last["versus_difficulty"]
    try:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(choice, f, indent=1)
    except OSError:
        pass
    choice["map_path"] = dict(maps)[map_name]
    return choice


def interface_options():
    """Raw data (every unit you can see) and a small feature layer, which is
    what lets the mod click units to select them."""
    camera = sc.SpatialCameraSetup(width=FEATURE_WIDTH)
    camera.resolution.x = camera.resolution.y = FEATURE
    camera.minimap_resolution.x = camera.minimap_resolution.y = FEATURE
    return sc.InterfaceOptions(raw=True, score=True, feature_layer=camera)


def start_game(choice):
    """Start StarCraft II for the API, create the game and join it."""
    print("Starting StarCraft II. This takes a little while.")
    speak("Starting StarCraft 2")
    game = sc2api.Game(fullscreen=True)
    game.connect()
    # Every A.I. of the lobby (a free-for-all: the API has no teams), or the one A.I.
    computers = choice.get("computers") or [
        {"race": choice["enemy"], "difficulty": choice["difficulty"], "build": choice.get("build")}]
    setup_players = [sc.PlayerSetup(type=sc.Participant, race=RACE_ENUM[choice["race"]])]
    setup_players += [sc.PlayerSetup(type=sc.Computer, race=RACE_ENUM[c["race"]],
                                     difficulty=getattr(sc, c["difficulty"]),
                                     ai_build=getattr(sc, c.get("build") or "RandomBuild"))
                      for c in computers]
    created, _ = game.request(create_game=sc.RequestCreateGame(
        local_map=sc.LocalMap(map_path=maplist.playable_path(choice["map"], choice["map_path"])),
        player_setup=setup_players,
        realtime=True))
    if created.HasField("error"):
        log(f"create_game by path: {created.error} {created.error_details}")
        with open(choice["map_path"], "rb") as f:
            data = f.read()
        created, _ = game.request(create_game=sc.RequestCreateGame(
            local_map=sc.LocalMap(map_data=data), player_setup=setup_players, realtime=True))
        if created.HasField("error"):
            game.close()
            raise sc2api.ApiError(f"The game could not be made: {created.error_details or created.error}")
    joined, _ = game.request(join_game=sc.RequestJoinGame(
        race=RACE_ENUM[choice["race"]], options=interface_options()))
    if joined.HasField("error"):
        game.close()
        raise sc2api.ApiError(f"Could not join the game: {joined.error_details or joined.error}")
    return game, joined.player_id


# ---------------------------------------------------------------- the match

def window_of(pid, wait=30):
    """The main window of process `pid` (the game we started), waiting for it."""
    user32 = ctypes.windll.user32
    found = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def check(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            found.append(hwnd)
        return True
    callback = proc(check)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        found.clear()
        user32.EnumWindows(callback, None)
        if found:
            return found[0]
        time.sleep(0.5)
    return None

def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


class P:
    """A point with x and y."""
    def __init__(self, x, y):
        self.x, self.y = x, y


def centre(units):
    units = list(units)
    return P(sum(u.pos.x for u in units) / len(units), sum(u.pos.y for u in units) / len(units))


class Match:
    SELF, NEUTRAL, ENEMY, VISIBLE = SELF, NEUTRAL, ENEMY, VISIBLE

    def __init__(self, game, player_id, choice, headless=False):
        self.g = game
        self.player_id = player_id
        self.choice = choice
        self.commands = queue.Queue()
        self.menu = None          # [(label, function)] of an open menu
        self.menu_title = ""
        self.menu_index = 0
        self.last_said = ""
        self.known = {}           # tag -> (unit_type, build_progress, health + shield, alliance)
        self.enemy_types = set()
        self.alerts = {}          # place -> time of the last "under attack" there
        self.enemy_at_base = 0.0
        self.blocked = False
        self.upgrades = set()
        self.first = True
        self.race = choice["race"] if choice["race"] != "Random" else "Terran"
        self.obs = None
        self.units = []
        self.by_tag = {}
        self.bases = []
        self.scanner = scan.Scanner(self)
        self.selected = set()
        self.after_camera = []      # actions to send once the camera has moved
        self.pending = None         # an order waiting for a place: (ability, tags, label)
        self.placing = None         # a building waiting for a spot
        self.typing = False
        self.start_index = 0
        self.camera = P(0, 0)
        self.camera_target = None
        self.quiet_selection = 0.0  # the mod selected something itself: not said again
        self.recheck_bases = None
        self._load_data()
        self._load_map()
        self.headless = headless
        self.said = []
        self.hwnd = None if headless else (window_of(game.process.pid) or gamewin.find_window())
        self.hook = None if headless else keyhook.KeyHook(self._on_key)

    # ---- game data

    def _load_data(self):
        data, _ = self.g.request(data=sc.RequestData(unit_type_id=True, ability_id=True,
                                                     upgrade_id=True))
        self.unit_data = {u.unit_id: u for u in data.units}
        self.by_name = {}
        for u in data.units:
            if u.name and u.available:
                self.by_name.setdefault(u.name, u.unit_id)
        self.abilities = {a.ability_id: a for a in data.abilities}
        self.makes = {u.ability_id: u.unit_id for u in data.units if u.ability_id}
        self.upgrade_names = {u.upgrade_id: u.name for u in data.upgrades}
        self.research = {u.ability_id: u for u in data.upgrades if u.ability_id}

    def _load_map(self):
        info, _ = self.g.request(game_info=sc.RequestGameInfo())
        self.map_name = info.map_name
        self.starts = [P(p.x, p.y) for p in info.start_raw.start_locations]
        self.all_starts = list(self.starts)
        grid = info.start_raw.placement_grid
        self.grid_w, self.grid_h = grid.size.x, grid.size.y
        self.placement_bits = grid.data
        self.map_area = info.start_raw.playable_area
        area = info.start_raw.playable_area
        self.middle = P((area.p0.x + area.p1.x) / 2, (area.p0.y + area.p1.y) / 2)
        self.home = None

    def name(self, unit_type):
        data = self.unit_data.get(unit_type)
        return gd.spoken(data.name) if data else f"unit {unit_type}"

    def raw_name(self, unit_type):
        data = self.unit_data.get(unit_type)
        return data.name if data else ""

    def is_structure(self, unit_type):
        data = self.unit_data.get(unit_type)
        return bool(data) and data_pb2.Structure in data.attributes

    def same_kind(self, a, b):
        """A unit changing mode (depot lowered, tank sieged) is not a new unit."""
        da, db = self.unit_data.get(a), self.unit_data.get(b)
        aliases_a = {a, da.unit_alias} if da else {a}
        aliases_b = {b, db.unit_alias} if db else {b}
        return bool(aliases_a & aliases_b - {0})

    # ---- where things are

    def where(self, pos):
        if self.home is not None and dist(pos, self.home) < 16:
            return "in your main base"
        for start in self.starts:
            if dist(pos, start) < 16:
                return "at the enemy's main base" if len(self.starts) == 1 else "at a possible enemy base"
        ref = self.home or self.middle
        dx, dy = pos.x - ref.x, pos.y - ref.y
        sector = int(((math.degrees(math.atan2(dy, dx)) + 22.5) % 360) // 45)
        far = math.hypot(dx, dy)
        how = "close " if far < 35 else "far " if far > 90 else ""
        return f"{how}{gd.COMPASS[sector]} of your base"

    def compass_of(self, pos, ref):
        dx, dy = pos.x - ref.x, pos.y - ref.y
        return gd.COMPASS[int(((math.degrees(math.atan2(dy, dx)) + 22.5) % 360) // 45)]

    # ---- keys (hook thread: only queue the work)

    def _on_key(self, vk, ctrl, shift, alt):
        if not gamewin.is_foreground(self.hwnd):
            return False
        if self.typing:
            if vk in (VK["RETURN"], VK["ESCAPE"]):
                self.typing = False      # the message is sent or dropped
            return False
        plain = not (ctrl or alt or shift)
        if vk == VK["RETURN"] and shift and not (ctrl or alt) and self.menu is None:
            self.typing = True           # Shift+Enter: the game's chat box
            self.commands.put("typing")
            return False
        if self.menu is not None and plain:
            command = {VK["UP"]: "menu_prev", VK["LEFT"]: "menu_prev", VK["DOWN"]: "menu_next",
                       VK["RIGHT"]: "menu_next", VK["HOME"]: "menu_first", VK["END"]: "menu_last",
                       VK["RETURN"]: "menu_do", VK["ESCAPE"]: "menu_close"}.get(vk)
            if command:
                self.commands.put(command)
                return True
        if self.placing is not None:
            if ctrl and not (shift or alt) and vk in (VK["DOWN"], VK["UP"]):
                self.commands.put("spot_next" if vk == VK["DOWN"] else "spot_prev")
                return True
            if plain and vk in (VK["RETURN"], VK["ESCAPE"]):
                self.commands.put("place" if vk == VK["RETURN"] else "cancel")
                return True
        if self.pending is not None and plain and vk == VK["ESCAPE"]:
            self.commands.put("cancel")
            return True
        command = None
        if vk in (VK["NEXT"], VK["PRIOR"]) and not alt:
            down = vk == VK["NEXT"]
            if ctrl and not shift:
                command = "category_next" if down else "category_prev"
            elif shift and not ctrl:
                command = "sub_next" if down else "sub_prev"
            elif plain:
                command = "item_next" if down else "item_prev"
        elif vk == VK["END"] and plain:
            command = "look"
        elif vk in (VK["OPEN"], VK["CLOSE"]) and not (ctrl or alt):
            command = ("click_left" if vk == VK["OPEN"] else "click_right") + ("_queued" if shift else "")
        elif vk == VK["BACKSLASH"] and plain:
            command = "build_menu"
        elif vk == VK["RETURN"] and plain:
            command = "pick_menu"
        elif vk in (VK["DOWN"], VK["UP"]) and shift and not (ctrl or alt):
            command = "start_next" if vk == VK["DOWN"] else "start_prev"
        elif ctrl and shift and not alt and vk in KEYS:
            command = KEYS[vk]
        if command:
            self.commands.put(command)
            return True
        return False

    # ---- main loop

    def run(self):
        self.hook.start()
        try:
            next_look = 0.0
            while True:
                now = time.monotonic()
                if now >= next_look:
                    next_look = now + TICK
                    obs, resp = self.g.request(observation=sc.RequestObservation())
                    if obs.player_result:
                        self._game_over(obs)
                        return
                    self.obs = obs
                    self._update(obs)
                    self._flush_after_camera()
                # Keys are answered as soon as they come, between looks.
                try:
                    command = self.commands.get(timeout=max(0.01, next_look - time.monotonic()))
                except queue.Empty:
                    continue
                self.run_command(command)
        finally:
            self.hook.stop()

    def run_command(self, command):
        log(f"KEY {command}")
        try:
            getattr(self, "do_" + command)()
        except sc2api.ApiError as e:
            self.say(f"That did not work: {e}")
        except Exception as e:
            import traceback
            log(f"ERROR {command}: {e}\n{traceback.format_exc()}")
            self.say("Something went wrong; it is in the log")
    def _game_over(self, obs):
        result = {r.player_id: r.result for r in obs.player_result}.get(self.player_id)
        words = {sc.Victory: "Victory!", sc.Defeat: "Defeat.", sc.Tie: "A tie."}.get(result,
                                                                                 "The game is over.")
        log(f"END {words}")
        speak(words)
        self.result = result

    def say(self, text, interrupt=True):
        if text:
            self.last_said = text
            if self.headless:
                log(f"SAY {text}")
                self.said.append(text)
            else:
                speak(text, interrupt=interrupt)

    # ---- what changed since the last look

    def mine(self, done=True):
        return [u for u in self.units if u.alliance == SELF and (not done or u.build_progress >= 1)]

    def _update(self, obs):
        o = obs.observation
        raw = o.raw_data
        self.units = list(raw.units)
        self.by_tag = {u.tag: u for u in self.units}
        self.camera = P(raw.player.camera.x, raw.player.camera.y)
        self.visibility = raw.map_state.visibility
        common_ = o.player_common
        now = time.monotonic()
        news = []

        if self.first:
            self._first_look(common_)
        elif self.recheck_bases and o.game_loop > 0:
            self.recheck_bases = None
            self._find_bases()

        made, finished, started_, damaged = {}, {}, {}, []
        for u in self.units:
            if u.alliance != SELF:
                continue
            raw_name = self.raw_name(u.unit_type)
            hp = u.health + u.shield
            before = self.known.get(u.tag)
            if before is None:
                if not self.first and raw_name not in gd.QUIET:
                    if u.build_progress < 1:
                        started_[u.unit_type] = started_.get(u.unit_type, 0) + 1
                    else:
                        made[u.unit_type] = made.get(u.unit_type, 0) + 1
            else:
                if before[1] < 1 <= u.build_progress and raw_name not in gd.QUIET:
                    finished[u.unit_type] = finished.get(u.unit_type, 0) + 1
                elif (before[0] != u.unit_type and raw_name not in gd.QUIET and u.build_progress >= 1
                      and not self.same_kind(before[0], u.unit_type)):
                    made[u.unit_type] = made.get(u.unit_type, 0) + 1
                if hp < before[2] - 0.5:
                    damaged.append(u)
        for kind, what in ((started_, "started"), (finished, "finished"), (made, "ready")):
            for unit_type, n in kind.items():
                news.append(f"{gd.count(n, self.name(unit_type))} {what}")

        # Losses and kills since the last look.
        lost, killed = {}, {}
        built_now = bool(started_)
        for tag in raw.event.dead_units:
            before = self.known.pop(tag, None)
            if before is None:
                continue
            unit_type, _, _, alliance = before
            raw_name = self.raw_name(unit_type)
            if raw_name in gd.QUIET:
                continue
            if alliance == SELF:
                if raw_name == "Drone" and built_now:
                    continue   # it became the new building
                lost[unit_type] = lost.get(unit_type, 0) + 1
            elif alliance == ENEMY:
                killed[unit_type] = killed.get(unit_type, 0) + 1
        for unit_type, n in lost.items():
            news.append(f"{gd.count(n, self.name(unit_type))} lost")
        for unit_type, n in killed.items():
            news.append(f"Killed {gd.count(n, 'enemy ' + self.name(unit_type))}")

        # Under attack, at most every 12 seconds per place.
        if damaged and not self.first:
            place = self.where(centre(damaged))
            if now - self.alerts.get(place, 0) > 12:
                self.alerts[place] = now
                kinds = {}
                for u in damaged:
                    kinds[u.unit_type] = kinds.get(u.unit_type, 0) + 1
                what = ", ".join(gd.count(n, self.name(t)) for t, n in kinds.items())
                news.insert(0, f"Under attack {place}: {what}")

        # Enemies.
        new_types = {}
        near_base = []
        for u in self.units:
            if u.alliance != ENEMY or u.display_type != VISIBLE:
                continue
            raw_name = self.raw_name(u.unit_type)
            if u.unit_type not in self.enemy_types and raw_name not in gd.QUIET:
                self.enemy_types.add(u.unit_type)
                new_types.setdefault(u.unit_type, []).append(u)
            if (self.home is not None and dist(u.pos, self.home) < 25
                    and not self.is_structure(u.unit_type) and raw_name not in gd.WORKERS):
                near_base.append(u)
        for unit_type, seen in new_types.items():
            news.append(f"Enemy {self.name(unit_type)} spotted {self.where(centre(seen))}")
        if near_base and now - self.enemy_at_base > 20:
            self.enemy_at_base = now
            kinds = {}
            for u in near_base:
                kinds[u.unit_type] = kinds.get(u.unit_type, 0) + 1
            news.insert(0, "Enemies at your base: " +
                        ", ".join(gd.count(n, self.name(t)) for t, n in kinds.items()))

        # Supply.
        if common_.food_cap < 200 and common_.food_used >= common_.food_cap and not self.blocked:
            self.blocked = True
            news.append("Supply blocked")
        elif common_.food_used < common_.food_cap:
            self.blocked = False

        # Research.
        for upgrade in raw.player.upgrade_ids:
            if upgrade not in self.upgrades:
                self.upgrades.add(upgrade)
                if not self.first:
                    news.append(f"Research complete: {gd.spoken(self.upgrade_names.get(upgrade, ''))}")

        for alert in o.alerts:
            try:
                alert_name = sc.Alert.Name(alert)
            except ValueError:
                continue
            if alert_name in ("NuclearLaunchDetected", "NydusWormDetected"):
                news.insert(0, gd.spoken(alert_name))

        # Remember everything for next time.
        for u in self.units:
            if u.alliance in (SELF, ENEMY):
                self.known[u.tag] = (u.unit_type, u.build_progress, u.health + u.shield, u.alliance)
        # What the game's own keys and clicks selected.
        selected = {u.tag for u in self.units if u.is_selected and u.alliance == SELF}
        if (selected != self.selected and not self.first and selected
                and time.monotonic() > self.quiet_selection):
            news.insert(0, self.selection_words(selected))
        self.selected = selected
        self.first = False
        if news:
            log("NEWS " + " | ".join(news))
            self.say(". ".join(news), interrupt=False)

    def _first_look(self, common_):
        halls = [u for u in self.mine() if self.raw_name(u.unit_type) in gd.TOWNHALLS]
        self.home = P(halls[0].pos.x, halls[0].pos.y) if halls else self.middle
        self.race = RACE_NAME.get(self.unit_data[halls[0].unit_type].race, "Terran") if halls else "Terran"
        self.starts = [s for s in self.starts if dist(s, self.home) > 10]
        self._find_bases()
        for upgrade in self.obs.observation.raw_data.player.upgrade_ids:
            self.upgrades.add(upgrade)
        side = self.compass_of(self.home, self.middle)
        if len(self.starts) == 1:
            enemy = f"The enemy starts in the {self.compass_of(self.starts[0], self.middle)}."
        else:
            enemy = f"The enemy starts in one of {len(self.starts)} places."
        text = (f"Game on {self.map_name}. You are {self.race}, your base is in the {side}. "
                f"{enemy} Control Shift R for resources.")
        log("START " + text)
        self.say(text)

    # ---- orders

    def act(self, ability, tags, pos=None, target=None, queue_it=False, quiet=False):
        command = raw_pb2.ActionRawUnitCommand(ability_id=ability, unit_tags=list(tags),
                                               queue_command=queue_it)
        if pos is not None:
            command.target_world_space_pos.x, command.target_world_space_pos.y = pos.x, pos.y
        if target is not None:
            command.target_unit_tag = target
        done, _ = self.g.request(action=sc.RequestAction(
            actions=[sc.Action(action_raw=raw_pb2.ActionRaw(unit_command=command))]))
        result = done.result[0] if done.result else SUCCESS
        log(f"ACT {ability} x{len(tags)} -> {error_pb2.ActionResult.Name(result)}")
        if result != SUCCESS:
            if not quiet:
                self.say(gd.spoken(error_pb2.ActionResult.Name(result)))
            return False
        return True

    def owned_types(self):
        types = set()
        for u in self.mine():
            types.add(u.unit_type)
            data = self.unit_data.get(u.unit_type)
            if data:
                types.update(data.tech_alias)
                if data.unit_alias:
                    types.add(data.unit_alias)
        return types

    def cost_words(self, raw_name):
        data = self.unit_data[self.by_name[raw_name]]
        minerals = data.mineral_cost
        if self.race == "Zerg" and raw_name in gd.BUILD["Zerg"]:
            minerals -= 50   # the game counts the drone in
        words = f"{minerals} minerals"
        if data.vespene_cost:
            words += f", {data.vespene_cost} gas"
        return words

    def needs(self, raw_name):
        """'needs Spawning Pool' when its requirement is missing, else ''."""
        data = self.unit_data[self.by_name[raw_name]]
        if data.tech_requirement and data.tech_requirement not in self.owned_types():
            return f"needs {self.name(data.tech_requirement)}"
        return ""

    def workers(self):
        name = gd.WORKER.get(self.race)
        return [u for u in self.mine() if self.raw_name(u.unit_type) == name]

    def builder(self, near):
        """The worker to send: one mining or idle, the nearest to `near`."""
        build_abilities = {self.unit_data[uid].ability_id for raw in gd.BUILD.get(self.race, [])
                           if (uid := self.by_name.get(raw))}
        free = [w for w in self.workers()
                if not any(o.ability_id in build_abilities for o in w.orders)]
        return min(free, key=lambda w: dist(w.pos, near)) if free else None

    # ---- placing buildings

    def resources(self):
        return [u for u in self.units if u.alliance == NEUTRAL
                and (u.mineral_contents or u.vespene_contents or "Mineral" in self.raw_name(u.unit_type)
                     or "Geyser" in self.raw_name(u.unit_type))]

    def query_spots(self, ability, spots, worker_tag, all_good=False):
        out = []
        for n in range(0, len(spots), 40):
            batch = spots[n:n + 40]
            reply, _ = self.g.request(query=query_pb2.RequestQuery(placements=[
                query_pb2.RequestQueryBuildingPlacement(
                    ability_id=ability, target_pos=common.Point2D(x=s.x, y=s.y),
                    placing_unit_tag=worker_tag) for s in batch],
                ignore_resource_requirements=True))
            out += [s for s, r in zip(batch, reply.placements) if r.result == SUCCESS]
            if out and not all_good:
                break
        return out

    def find_spot(self, raw_name, worker):
        ability = self.unit_data[self.by_name[raw_name]].ability_id
        radius = self.abilities[ability].footprint_radius if ability in self.abilities else 1.5
        odd = int(round(radius * 2)) % 2 == 1
        if raw_name in gd.TOWNHALLS:
            return self.expansion_spot(ability, worker, odd)
        anchors = [self.home]
        if self.race == "Protoss" and raw_name not in ("Pylon", "Nexus"):
            anchors = [P(u.pos.x, u.pos.y) for u in self.mine()
                       if self.raw_name(u.unit_type) == "Pylon"]
            if not anchors:
                self.say("Build a Pylon first: Protoss buildings need its power")
                return None
        stuff = self.resources()
        spots = []
        for anchor in anchors:
            for r in range(3, 16):
                for k in range(16):
                    angle = 2 * math.pi * k / 16 + r * 0.37
                    x = round(anchor.x + r * math.cos(angle)) + (0.5 if odd else 0)
                    y = round(anchor.y + r * math.sin(angle)) + (0.5 if odd else 0)
                    spot = P(x, y)
                    if all(dist(spot, s.pos) > 6 for s in stuff):
                        spots.append((dist(spot, anchor), spot))
        spots = [s for _, s in sorted(spots, key=lambda t: t[0])]
        addon = raw_name in ("Barracks", "Factory", "Starport")
        depot = self.unit_data[self.by_name["SupplyDepot"]].ability_id if addon else None
        for n in range(0, len(spots), 40):
            good = self.query_spots(ability, spots[n:n + 40], worker.tag)
            if addon and good:
                room = self.query_spots(depot, [P(s.x + 2.5, s.y - 0.5) for s in good], worker.tag)
                room_keys = {(r.x, r.y) for r in room}
                good = [s for s in good if (s.x + 2.5, s.y - 0.5) in room_keys]
            if good:
                return good[0]
        return None

    def expansion_spot(self, ability, worker, odd):
        """The nearest free base: a cluster of minerals with no town hall at it."""
        minerals = self.minerals()
        clusters = []
        for m in minerals:
            for c in clusters:
                if dist(m.pos, c[0].pos) < 9:
                    c.append(m)
                    break
            else:
                clusters.append([m])
        halls = [u for u in self.units if self.raw_name(u.unit_type) in gd.TOWNHALLS]
        free = [c for c in clusters if len(c) >= 4
                and not any(dist(h.pos, centre(c)) < 14 for h in halls)]
        free.sort(key=lambda c: dist(centre(c), self.home))
        for cluster in free[:3]:
            mid = centre(cluster)
            spots = []
            for r in range(5, 11):
                for k in range(24):
                    angle = 2 * math.pi * k / 24
                    spot = P(round(mid.x + r * math.cos(angle)) + (0.5 if odd else 0),
                             round(mid.y + r * math.sin(angle)) + (0.5 if odd else 0))
                    if all(dist(spot, m.pos) > 5.5 for m in cluster):
                        spots.append(spot)
            spots.sort(key=lambda s: sum(dist(s, m.pos) for m in cluster))
            good = self.query_spots(ability, spots, worker.tag)
            if good:
                return good[0]
        return None

    def build(self, raw_name):
        if raw_name in gd.ADDONS:
            return self.build_addon(raw_name)
        if raw_name == gd.GAS.get(self.race):
            return self.do_gas()
        if raw_name not in self.by_name:
            self.say(f"{gd.spoken(raw_name)} is not in this game")
            return
        missing = self.needs(raw_name)
        if missing:
            self.say(f"{gd.spoken(raw_name)} {missing}")
            return
        worker = self.builder(self.home)
        if worker is None:
            self.say(f"No {gd.spoken(gd.WORKER[self.race])} free to build")
            return
        spot = self.find_spot(raw_name, worker)
        if spot is None:
            self.say(f"No room found for a {gd.spoken(raw_name)}")
            return
        ability = self.unit_data[self.by_name[raw_name]].ability_id
        if self.act(ability, [worker.tag], pos=spot):
            mineral = self.nearest_mineral(spot)
            if self.race != "Zerg" and mineral:   # back to mining afterwards
                self.act(SMART, [worker.tag], target=mineral, queue_it=True, quiet=True)
            self.say(f"Building {gd.spoken(raw_name)} {self.where(spot)}")

    def build_addon(self, raw_name):
        producer = gd.ADDONS[raw_name]
        free = [u for u in self.mine() if self.raw_name(u.unit_type) == producer
                and not u.add_on_tag and not u.orders]
        if not free:
            self.say(f"No idle {gd.spoken(producer)} without an add-on")
            return
        ability = self.unit_data[self.by_name[raw_name]].ability_id
        target = free[0]
        if (self.act(ability, [target.tag], quiet=True)
                or self.act(ability, [target.tag], pos=P(target.pos.x, target.pos.y))):
            self.say(f"Building {gd.spoken(raw_name)}")

    def minerals(self):
        return [u for u in self.units if u.alliance == NEUTRAL
                and "MineralField" in self.raw_name(u.unit_type)]

    def nearest_mineral(self, near):
        minerals = self.minerals()
        return min(minerals, key=lambda m: dist(m.pos, near)).tag if minerals else None

    def train(self, raw_name):
        if raw_name not in self.by_name:
            self.say(f"{gd.spoken(raw_name)} is not in this game")
            return
        data = self.unit_data[self.by_name[raw_name]]
        producers = [u for u in self.mine() if raw_name in gd.TRAIN.get(self.raw_name(u.unit_type), [])]
        if data.require_attached:
            labs = {u.tag for u in self.mine() if self.raw_name(u.unit_type).endswith("TechLab")}
            producers = [u for u in producers if u.add_on_tag in labs]
        if not producers:
            where_from = [p for p, units in gd.TRAIN.items() if raw_name in units]
            need = "a Tech Lab" if data.require_attached else gd.spoken(where_from[0]) if where_from else "a building"
            self.say(f"No {need} to make a {gd.spoken(raw_name)}" if raw_name != "Drone" or self.race != "Zerg"
                     else "No larva")
            return
        missing = self.needs(raw_name)
        if missing:
            self.say(f"{gd.spoken(raw_name)} {missing}")
            return
        common_ = self.obs.observation.player_common
        if data.food_required > common_.food_cap - common_.food_used:
            self.say("Not enough supply")
            return
        producer = min(producers, key=lambda u: len(u.orders))
        if self.act(data.ability_id, [producer.tag]):
            self.say(f"Training {gd.spoken(raw_name)}")

    # ---- the map: bases and places

    def placeable(self, x, y):
        if not (0 <= x < self.grid_w and 0 <= y < self.grid_h):
            return False
        i = y * self.grid_w + x
        return bool(self.placement_bits[i >> 3] >> (7 - (i & 7)) & 1)

    def _find_bases(self):
        resources = [(self.raw_name(u.unit_type), u.pos) for u in self.units if u.alliance == NEUTRAL]
        bases = scan.find_bases(resources, self.placeable, self.all_starts + [self.home])
        worker = next(iter(self.workers()), None)
        if worker is not None and bases:
            self._check_hall_spots(bases, worker)
        walk = {}
        if worker is not None and bases:
            try:
                reply, _ = self.g.request(query=query_pb2.RequestQuery(pathing=[
                    query_pb2.RequestQueryPathing(unit_tag=worker.tag,
                                                  end_pos=common.Point2D(x=b.spot.x, y=b.spot.y))
                    for b in bases]))
                walk = {id(b): r.distance for b, r in zip(bases, reply.pathing)}
            except sc2api.ApiError as e:
                log(f"pathing query: {e}")

        def order_key(b):   # your main first, then by how far a worker walks
            return (dist(b.spot, self.home) > 4,
                    walk.get(id(b)) or 10000 + dist(b.spot, self.home))
        self.bases = scan.number_bases(bases, self.home, self.all_starts, order_key)
        log("BASES " + "; ".join(f"B{b.number} {b.spot.x},{b.spot.y} m{len(b.minerals)} g{len(b.geysers)}"
                                 f"{' start' if b.start else ''}{' rich' if b.rich else ''}"
                                 f"{' blocked: ' + b.blocked if b.blocked else ''}"
                                 for b in self.bases))

    def _check_hall_spots(self, bases, worker):
        """Ask the game which of each base's spots takes a town hall; a start
        position (and your own main) is right as it is."""
        hall = {"Terran": "CommandCenter", "Protoss": "Nexus", "Zerg": "Hatchery"}.get(self.race)
        if hall not in self.by_name:
            return
        if self.obs is not None and self.obs.observation.game_loop == 0:
            # A real-time game answers no placement questions until its clock
            # runs (a few seconds after joining): ask once it does (_update).
            self.recheck_bases = True
            return
        ability = self.unit_data[self.by_name[hall]].ability_id
        asked = []
        for b in bases:
            if any(dist(b.candidates[0], s) < 0.1 for s in self.all_starts + [self.home]):
                continue
            asked += [(b, spot) for spot in b.candidates]
        if not asked:
            return
        answers = []
        for n in range(0, len(asked), 400):
            part = asked[n:n + 400]
            reply, _ = self.g.request(query=query_pb2.RequestQuery(placements=[
                query_pb2.RequestQueryBuildingPlacement(
                    ability_id=ability, target_pos=common.Point2D(x=s.x, y=s.y),
                    placing_unit_tag=worker.tag) for _, s in part], ignore_resource_requirements=True))
            answers += list(zip(part, reply.placements))
        if any(r.result == error_pb2.NotSupported for _, r in answers):
            # The game takes no placement questions in the first moments of a
            # real-time match: ask again shortly (see _update).
            self.recheck_tries = getattr(self, "recheck_tries", 0) + 1
            self.recheck_bases = self.recheck_tries < 20
            log("BASES placement not answered yet; asking again")
            return
        self.recheck_bases = None
        chosen, reasons = {}, {}
        for (b, spot), r in answers:
            if r.result == SUCCESS and id(b) not in chosen:
                chosen[id(b)] = spot
            elif r.result != SUCCESS and id(b) not in reasons:
                reasons[id(b)] = error_pb2.ActionResult.Name(r.result)
        for b in bases:
            if id(b) in chosen:
                b.spot = chosen[id(b)]
            elif id(b) in reasons:
                rocks = [u for u in self.units if u.alliance == NEUTRAL
                         and scan.object_kind(self.raw_name(u.unit_type)) == "Rocks"
                         and dist(u.pos, b.spot) < 7]
                b.blocked = "rocks" if rocks else reasons[id(b)]
    def base_at(self, pos, reach=12):
        near = [b for b in self.bases if dist(b.spot, pos) < reach]
        return min(near, key=lambda b: dist(b.spot, pos)) if near else None

    def visible_at(self, pos):
        """0: never seen, 1: seen before (in the fog), 2: in sight."""
        v = getattr(self, "visibility", None)
        if v is None or not v.data:
            return 2
        x, y, w = int(pos.x), int(pos.y), v.size.x
        if not (0 <= x < w and 0 <= y < v.size.y):
            return 0
        return v.data[y * w + x]

    def hall_at(self, pos, reach=4):
        for u in self.units:
            if (u.alliance in (SELF, ENEMY) and self.raw_name(u.unit_type) in gd.TOWNHALLS
                    and dist(u.pos, pos) < reach):
                return u
        return None

    def base_words(self, base):
        words = f"B{base.number}"
        hall = self.hall_at(base.spot)
        if hall is not None and hall.alliance == SELF:
            words += " yours"
            if hall.build_progress < 1:
                words += f", {self.name(hall.unit_type)} {int(hall.build_progress * 100)} percent built"
        elif hall is not None:
            words += " enemy" + ("" if hall.display_type == VISIBLE else ", last seen")
        else:
            seen = self.visible_at(base.spot)
            words += " empty" if seen == 2 else " empty when last seen" if seen == 1 else " not seen"
        if base.blocked == "rocks" and hall is None:
            words += ", blocked by rocks"
        elif base.blocked and hall is None:
            words += ", no room for a town hall"
        if base.start and base.number != 1:
            words += ", a start"
        if base.rich:
            words += ", rich"
        return words

    def place_words(self, pos, near_base=True):
        """'at B3', 'in your main' or '45 north-east' (from your main)."""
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

    # ---- words for a unit

    def generic(self, ability):
        data = self.abilities.get(ability)
        return (data.remaps_to_ability_id or ability) if data else ability

    def order_words(self, u):
        if not u.orders:
            return ""
        order = u.orders[0]
        made = self.makes.get(order.ability_id)
        if made:
            if u.alliance == SELF and self.raw_name(u.unit_type) in gd.WORKERS:
                return f"building {self.name(made)}"
            words = f"making {self.name(made)} {int(order.progress * 100)} percent"
            if len(u.orders) > 1:
                words += f", {len(u.orders)} in queue"
            return words
        if order.ability_id in self.research:
            name = gd.spoken(self.research[order.ability_id].name)
            return f"researching {name} {int(order.progress * 100)} percent"
        generic = self.generic(order.ability_id)
        if generic in (3666, 3667):
            target = self.by_tag.get(order.target_unit_tag)
            if target is not None and self.raw_name(target.unit_type) in gd.GAS.values():
                return "on gas"
            return "mining"
        words = {3674: "attacking", 16: "moving", 3794: "patrolling", 3793: "holding",
                 1: "moving"}.get(generic)
        if words:
            return words
        data = self.abilities.get(order.ability_id)
        return gd.spoken(data.friendly_name).lower() if data and data.friendly_name else ""

    def percent(self, now, most):
        return int(round(100 * now / most)) if most else 100

    def describe(self, u):
        parts = [self.name(u.unit_type)]
        raw_name = self.raw_name(u.unit_type)
        if u.alliance == SELF:
            if u.build_progress < 1:
                parts.append(f"{int(u.build_progress * 100)} percent built")
            else:
                addon = self.by_tag.get(u.add_on_tag) if u.add_on_tag else None
                if addon is not None:
                    parts.append("with " + ("Reactor" if "Reactor" in self.raw_name(addon.unit_type)
                                            else "Tech Lab"))
                doing = self.order_words(u)
                if doing:
                    parts.append(doing)
                elif (not self.is_structure(u.unit_type) or raw_name in gd.TRAIN) and raw_name != "Larva":
                    parts.append("idle")
                if u.ideal_harvesters:
                    parts.append(f"{u.assigned_harvesters} of {u.ideal_harvesters} workers")
                if u.cargo_space_taken:
                    parts.append(f"carrying {u.cargo_space_taken}")
        if u.display_type == VISIBLE:
            if u.health_max and u.health < u.health_max - 0.5:
                parts.append(f"health {self.percent(u.health, u.health_max)} percent")
            if u.shield_max and u.shield < u.shield_max - 0.5:
                parts.append(f"shields {self.percent(u.shield, u.shield_max)} percent")
        return ", ".join(parts)

    def information(self, u):
        owner = {SELF: "yours", ENEMY: "enemy", NEUTRAL: "neutral"}.get(u.alliance, "")
        parts = [f"{self.name(u.unit_type)}, {owner}"]
        if u.health_max:
            parts.append(f"health {int(u.health)} of {int(u.health_max)}")
        if u.shield_max:
            parts.append(f"shields {int(u.shield)} of {int(u.shield_max)}")
        if u.energy_max:
            parts.append(f"energy {int(u.energy)} of {int(u.energy_max)}")
        if u.build_progress < 1:
            parts.append(f"{int(u.build_progress * 100)} percent built")
        if u.mineral_contents:
            parts.append(f"{u.mineral_contents} minerals")
        if u.vespene_contents:
            parts.append(f"{u.vespene_contents} gas")
        doing = self.order_words(u) if u.alliance == SELF else ""
        if doing:
            parts.append(doing)
        if u.attack_upgrade_level or u.armor_upgrade_level or u.shield_upgrade_level:
            parts.append(f"weapons {u.attack_upgrade_level}, armour {u.armor_upgrade_level}"
                         + (f", shields {u.shield_upgrade_level}" if u.shield_upgrade_level else ""))
        if u.is_flying:
            parts.append("flying")
        if u.is_burrowed:
            parts.append("burrowed")
        if u.cloak in (1, 3):
            parts.append("cloaked")
        if u.display_type != VISIBLE:
            parts.append("last seen there")
        parts.append(self.place_words(u.pos))
        return ". ".join(p for p in parts if p)

    def selection_words(self, tags):
        units = [self.by_tag[t] for t in tags if t in self.by_tag]
        if len(units) == 1:
            return self.describe(units[0])
        kinds = {}
        for u in units:
            kinds[u.unit_type] = kinds.get(u.unit_type, 0) + 1
        return ", ".join(gd.count(n, self.name(t))
                         for t, n in sorted(kinds.items(), key=lambda kv: -kv[1])) or "Nothing selected"

    def unit_by_tag(self, tag):
        return self.by_tag.get(tag)

    def building_at(self, pos, reach):
        for u in self.units:
            if u.alliance in (SELF, ENEMY) and self.is_structure(u.unit_type) and dist(u.pos, pos) < reach:
                return u
        return None

    def neutral_at(self, pos):
        for u in self.units:
            if u.alliance == NEUTRAL and abs(u.pos.x - pos.x) < 0.6 and abs(u.pos.y - pos.y) < 0.6:
                return u
        return None

    def selection(self):
        return [self.by_tag[t] for t in self.selected if t in self.by_tag]

    # ---- the camera, the mouse and selecting

    def send(self, actions):
        done, _ = self.g.request(action=sc.RequestAction(actions=list(actions)))
        return list(done.result)

    def camera_to(self, pos):
        a = sc.Action()
        a.action_raw.camera_move.center_world_space.x = pos.x
        a.action_raw.camera_move.center_world_space.y = pos.y
        self.send([a])
        self.camera_target = P(pos.x, pos.y)

    def screen_point(self):
        """Where the camera's centre is on the screen (the place it was moved to)."""
        if self.hwnd is None:
            return None
        left, top, width, height = gamewin.client_rect(self.hwnd)
        return left + width * SCREEN_X, top + height * SCREEN_Y

    def select(self, unit, kind=spatial_pb2.ActionSpatialUnitSelectionPoint.Select):
        """Click the unit to select it: the camera goes to it first, and the
        click is sent once the game has moved the camera."""
        self.camera_to(unit.pos)
        self.after_camera.append([unit.tag, kind, 8])
        self.quiet_selection = time.monotonic() + 1.5

    def _flush_after_camera(self):
        keep = []
        for tag, kind, tries in self.after_camera:
            u = self.by_tag.get(tag)
            if u is None:
                continue
            k = FEATURE / FEATURE_WIDTH
            x = FEATURE / 2 + (u.pos.x - self.camera.x) * k
            y = FEATURE / 2 - (u.pos.y - self.camera.y) * k
            if not (1 <= x < FEATURE - 1 and 1 <= y < FEATURE - 1):
                if tries > 1:
                    keep.append([tag, kind, tries - 1])   # the camera has not moved yet
                continue
            a = sc.Action()
            point = a.action_feature_layer.unit_selection_point
            point.selection_screen_coord.x, point.selection_screen_coord.y = int(x), int(y)
            point.type = kind
            result = self.send([a])
            log(f"SELECT {self.raw_name(u.unit_type)} at {x:.1f},{y:.1f} -> {result}")
        self.after_camera = keep

    def do_look(self):
        """End: the camera (and the mouse) to the scanner's pick, or the spot being placed."""
        pos = self.current_place()
        if pos is None:
            self.say("Nothing picked")
            return
        self.camera_to(pos)
        spot = self.screen_point()
        if spot is not None:
            time.sleep(0.08)
            mouse.move(*spot)

    def current_place(self):
        if self.placing is not None:
            return self.placing["spots"][self.placing["index"]][0]
        r = self.scanner.refresh_pick()
        return r.pos if r is not None else None

    def _click(self, right):
        pos = self.current_place()
        if pos is None:
            self.say("Nothing picked")
            return
        target = getattr(self, "camera_target", None)
        if target is None or dist(target, pos) > 0.5 or dist(self.camera, pos) > 0.5:
            self.camera_to(pos)
            time.sleep(0.12)
        spot = self.screen_point()
        if spot is not None:
            mouse.tap(*spot, right=right)

    def do_click_left(self):
        self._click(False)

    def do_click_right(self):
        self._click(True)

    def do_click_left_queued(self):
        self._click(False)      # Shift is still held, so the game queues it

    def do_click_right_queued(self):
        self._click(True)

    def do_typing(self):
        self.say("Chat")

    # ---- the scanner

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

    def starts_list(self):
        others = sorted(self.starts, key=lambda s: dist(s, self.home))
        return [self.home] + others

    def _say_start(self):
        starts = self.starts_list()
        self.start_index %= len(starts)
        pos = starts[self.start_index]
        if self.start_index == 0:
            words = f"Start 1 of {len(starts)}, yours"
        else:
            base = self.base_at(pos, 4)
            words = f"Start {self.start_index + 1} of {len(starts)}"
            if base is not None:
                words += f", {self.base_words(base)}"
            words += f", {self.place_words(pos, near_base=False)}"
        self.scanner.picked = scan.Result(("start", self.start_index), pos, words, kind="start")
        self.say(words)

    def do_start_next(self):
        self.start_index += 1
        self._say_start()

    def do_start_prev(self):
        self.start_index -= 1
        self._say_start()

    # ---- orders from the menus

    def ability_name(self, ability):
        made = self.makes.get(ability)
        if made:
            return self.name(made)
        if ability in self.research:
            return gd.spoken(self.research[ability].name)
        data = self.abilities.get(ability)
        if data is None:
            return f"ability {ability}"
        return gd.spoken(data.button_name or data.friendly_name)

    def mode_change(self, unit, made):
        """Lifting off, lowering a depot, sieging: the same unit in another mode."""
        a, b = self.unit_data.get(unit.unit_type), self.unit_data.get(made)
        return bool(a and b and (b.unit_alias == unit.unit_type or a.unit_alias == made
                                 or (a.unit_alias and a.unit_alias == b.unit_alias)))

    def key_words(self, hotkey):
        """The game's hotkey as keys to press: "BC" is B then C."""
        return " then ".join(hotkey.split(",")[0]) if hotkey else ""

    def ability_cost(self, ability, unit):
        """(minerals, gas, supply) of what the ability makes or researches."""
        made = self.makes.get(ability)
        if made and unit is not None and self.mode_change(unit, made):
            return 0, 0, 0
        if made:
            data = self.unit_data[made]
            minerals, gas = data.mineral_cost, data.vespene_cost
            if unit is not None and unit.unit_type in data.tech_alias:   # a morph: pay the difference
                before = self.unit_data.get(unit.unit_type)
                if before:
                    minerals -= before.mineral_cost
                    gas -= before.vespene_cost
            if self.race == "Zerg" and self.raw_name(made) in gd.BUILD["Zerg"]:
                minerals -= 50
            return max(0, minerals), max(0, gas), data.food_required
        if ability in self.research:
            r = self.research[ability]
            return r.mineral_cost, r.vespene_cost, 0
        return 0, 0, 0

    def cost_label(self, ability, unit):
        minerals, gas, supply = self.ability_cost(ability, unit)
        words = []
        if minerals:
            words.append(f"{minerals} minerals")
        if gas:
            words.append(f"{gas} gas")
        if supply:
            words.append(f"{supply:g} supply")
        c = self.obs.observation.player_common
        short = []
        if minerals > c.minerals:
            short.append(f"{minerals - c.minerals} more minerals")
        if gas > c.vespene:
            short.append(f"{gas - c.vespene} more gas")
        if supply and supply > c.food_cap - c.food_used:
            short.append("more supply")
        text = ", ".join(words)
        if short:
            text += ", can't: needs " + " and ".join(short)
        return text

    def available(self, tag):
        reply, _ = self.g.request(query=query_pb2.RequestQuery(
            abilities=[query_pb2.RequestQueryAvailableAbilities(unit_tag=tag)],
            ignore_resource_requirements=True))
        if not reply.abilities:
            return []
        return [a.ability_id for a in reply.abilities[0].abilities]

    def ability_entries(self, unit, tags):
        entries = []
        for ability in self.available(unit.tag):
            if self.generic(ability) in PLAIN_ORDERS or ability in PLAIN_ORDERS:
                continue
            data = self.abilities.get(ability)
            name = self.ability_name(ability)
            made = self.makes.get(ability)
            builds = bool(made and data and data.is_building and data.target in (2, 3))
            verb = ""
            if builds:
                verb = "Build "
            elif made and self.mode_change(unit, made):
                verb = ""
                name = gd.spoken(data.friendly_name) if data and data.friendly_name else name
            elif made and not self.is_structure(made):
                verb = "Train " if self.raw_name(unit.unit_type) != "Larva" else "Morph "
            elif made:
                verb = "Upgrade to " if self.is_structure(unit.unit_type) else "Morph into "
            elif ability in self.research:
                verb = "Research "
            label = verb + name
            cost = self.cost_label(ability, unit)
            if cost:
                label += f", {cost}"
            if data and data.hotkey:
                label += f", key {self.key_words(data.hotkey)}"
            if builds:
                entries.append((label, lambda a=ability, m=made: self.start_placing(a, unit.tag, m)))
            elif data and data.target in NEEDS_TARGET:
                entries.append((label, lambda a=ability, n=verb + name: self.wait_for_target(a, tags, n)))
            else:
                entries.append((label, lambda a=ability, n=verb + name: self.order(a, tags, n)))
        return entries

    def order(self, ability, tags, label):
        if self.act(ability, tags):
            self.say(label)

    def wait_for_target(self, ability, tags, label):
        self.pending = (ability, list(tags), label)
        self.say(f"{label}: pick a place or a target with the scanner and press Enter. Escape cancels.")

    def apply_pending(self):
        ability, tags, label = self.pending
        r = self.scanner.refresh_pick()
        if r is None:
            self.say("Pick something with the scanner first")
            return
        data = self.abilities.get(ability)
        target = data.target if data else 2
        self.pending = None
        if r.unit is not None and target in (TARGET_UNIT, TARGET_POINT_OR_UNIT):
            ok = self.act(ability, tags, target=r.unit.tag)
        elif target == TARGET_UNIT:
            self.say("That needs a unit as the target")
            self.pending = (ability, tags, label)
            return
        else:
            ok = self.act(ability, tags, pos=P(r.pos.x, r.pos.y))
        if ok:
            self.say(f"{label}, {r.words.split(',')[0]}")

    def do_cancel(self):
        if self.placing is not None:
            self.placing = None
            self.say("Placing cancelled")
        elif self.pending is not None:
            self.pending = None
            self.say("Cancelled")

    # ---- Enter: the menu of the scanner's pick

    def do_pick_menu(self):
        if self.pending is not None:
            self.apply_pending()
            return
        r = self.scanner.refresh_pick()
        if r is None:
            self.selection_menu()
        elif r.kind == "unit":
            self.own_menu(r.unit)
        elif r.kind == "enemy":
            self.enemy_menu(r)
        else:
            self.place_menu(r)

    def own_menu(self, unit):
        self.select(unit)
        entries = self.ability_entries(unit, [unit.tag])
        if not self.is_structure(unit.unit_type):
            entries.append(("Select all of this kind on the screen",
                            lambda: self.select(unit, spatial_pb2.ActionSpatialUnitSelectionPoint.AllType)))
        entries.append(("Information", lambda: self.say(self.information(unit))))
        self.open_menu(self.describe(unit), entries)

    def own_movers(self):
        return [u for u in self.selection() if not self.is_structure(u.unit_type)]

    def enemy_menu(self, r):
        sel, army = self.own_movers(), self.army()
        entries = []
        if sel:
            tags = [u.tag for u in sel]
            entries.append((f"Attack it with the selection, {len(sel)} units",
                            lambda: self.act_target(ATTACK, tags, r.unit.tag, "Attacking")))
        if army:
            tags_a = [u.tag for u in army]
            entries.append((f"Attack it with the whole army, {len(army)} units",
                            lambda: self.act_target(ATTACK, tags_a, r.unit.tag, "Army attacking")))
        entries += self.move_entries(r)
        entries.append(("Information", lambda: self.say(self.information(r.unit))))
        self.open_menu(r.words.split(",")[0], entries)

    def move_entries(self, r):
        sel, army = self.own_movers(), self.army()
        pos = P(r.pos.x, r.pos.y)
        entries = []
        if sel:
            tags = [u.tag for u in sel]
            entries.append(("Move the selection there", lambda: self.act_say(MOVE, tags, pos, "Moving")))
            entries.append(("Attack move the selection there",
                            lambda: self.act_say(ATTACK, tags, pos, "Attack moving")))
        if army:
            tags_a = [u.tag for u in army]
            entries.append(("Attack move the army there",
                            lambda: self.act_say(ATTACK, tags_a, pos, "Army attack moving")))
        return entries

    def act_say(self, ability, tags, pos, words):
        if self.act(ability, tags, pos=pos):
            self.say(words)

    def act_target(self, ability, tags, target, words):
        if self.act(ability, tags, target=target):
            self.say(words)

    def place_menu(self, r):
        entries = []
        sel = self.own_movers()
        workers = [u for u in sel if self.raw_name(u.unit_type) in gd.WORKERS]
        if r.kind == "base" and self.hall_at(r.pos) is None:
            hall = {"Terran": "CommandCenter", "Protoss": "Nexus", "Zerg": "Hatchery"}[self.race]
            entries.append((f"Build a {gd.spoken(hall)} here, {self.cost_words(hall)}",
                            lambda: self.build_at_base(r.base, hall)))
        if r.kind == "resource" and r.key[0] == "minerals" and workers:
            entries.append((f"Mine here with {gd.count(len(workers), 'worker')}",
                            lambda: self.mine_at(r.base, workers)))
        if r.kind == "resource" and r.key[0] == "gas" and self.building_at(r.pos, 1.0) is None:
            gas = gd.GAS[self.race]
            entries.append((f"Build a {gd.spoken(gas)} here, {self.cost_words(gas)}",
                            lambda: self.build_gas_at(r.pos)))
        if r.kind == "object" and sel and r.unit is not None:
            tags = [u.tag for u in sel]
            entries.append(("Attack it with the selection",
                            lambda: self.act_target(ATTACK, tags, r.unit.tag, "Attacking")))
        entries += self.move_entries(r)
        if r.unit is not None:
            entries.append(("Information", lambda: self.say(self.information(r.unit))))
        self.open_menu(r.words.split(",")[0], entries)

    def selection_menu(self):
        sel = self.selection()
        if not sel:
            self.say("Nothing picked and nothing selected")
            return
        first = sel[0]
        same = [u.tag for u in sel if u.unit_type == first.unit_type]
        self.open_menu(self.selection_words(self.selected), self.ability_entries(first, same))

    def mine_at(self, base, workers):
        minerals = [u for u in self.minerals() if any(dist(u.pos, p) < 0.6 for p in base.minerals)]
        if not minerals:
            self.say("No minerals left there")
            return
        target = max(minerals, key=lambda m: m.mineral_contents)
        if self.act(SMART, [w.tag for w in workers], target=target.tag):
            self.say(f"{gd.count(len(workers), 'worker')} mining at B{base.number}")

    def build_at_base(self, base, hall):
        worker = self.builder(base.spot)
        if worker is None:
            self.say("No worker free to build")
            return
        ability = self.unit_data[self.by_name[hall]].ability_id
        if self.act(ability, [worker.tag], pos=P(base.spot.x, base.spot.y)):
            self.say(f"Building {gd.spoken(hall)} at B{base.number}")

    def build_gas_at(self, pos):
        geyser = self.neutral_at(pos)
        worker = self.builder(pos)
        if geyser is None or worker is None:
            self.say("No worker free to build" if worker is None else "No geyser there")
            return
        gas = gd.GAS[self.race]
        if self.act(self.unit_data[self.by_name[gas]].ability_id, [worker.tag], target=geyser.tag):
            self.say(f"Building {gd.spoken(gas)}")

    # ---- placing a building on a spot (Ctrl+Down / Ctrl+Up, Enter)

    def nearest_worker(self, near):
        free = self.workers()
        return min(free, key=lambda w: dist(w.pos, near)) if free else None

    def do_build_menu(self):
        """Backslash: the buildings the worker nearest to the pick can start."""
        r = self.scanner.refresh_pick()
        near = r.pos if r is not None else self.home
        worker = self.nearest_worker(near)
        if worker is None:
            self.say("No worker to build with")
            return
        entries = []
        offered = set()
        for ability in self.available(worker.tag):
            made = self.makes.get(ability)
            data = self.abilities.get(ability)
            if not made or not data or not data.is_building:
                continue
            offered.add(self.raw_name(made))
            label = f"{self.name(made)}, {self.cost_label(ability, worker)}"
            if data.hotkey:
                label += f", key {self.key_words(data.hotkey)}"
            entries.append((label, lambda a=ability, m=made: self.start_placing(a, worker.tag, m)))
        order = {name: n for n, name in enumerate(gd.BUILD.get(self.race, []))}
        entries.sort(key=lambda e: order.get(gd.unspoken(e[0].split(",")[0]), 99))
        for raw_name in gd.BUILD.get(self.race, []):
            if raw_name not in offered and raw_name in self.by_name:
                why = self.needs(raw_name) or "not possible now"
                entries.append((f"{gd.spoken(raw_name)}, can't: {why}",
                                lambda n=raw_name, w=why: self.say(f"{gd.spoken(n)}: {w}")))
        self.open_menu(f"Build with {self.name(worker.unit_type)}", entries)

    def start_placing(self, ability, worker_tag, made):
        worker = self.by_tag.get(worker_tag)
        if worker is None:
            self.say("That worker is gone")
            return
        raw_name = self.raw_name(made)
        data = self.abilities.get(ability)
        if raw_name in gd.GAS.values():
            geysers = [u for u in self.resources() if self.building_at(u.pos, 1.0) is None
                       and "Geyser" in self.raw_name(u.unit_type)]
            geysers.sort(key=lambda g: dist(g.pos, self.home))
            spots = [(P(g.pos.x, g.pos.y), g.tag) for g in geysers[:12]]
        elif raw_name in gd.TOWNHALLS:
            spots = [(P(b.spot.x, b.spot.y), None) for b in self.bases if self.hall_at(b.spot, 6) is None]
            good = self.query_spots(ability, [s for s, _ in spots], worker.tag, all_good=True)
            keys = {(s.x, s.y) for s in good}
            spots = [s for s in spots if (s[0].x, s[0].y) in keys]
        else:
            r = self.scanner.refresh_pick()
            anchor = self.home
            if (r is not None and r.kind in ("unit", "base", "start")
                    and (r.unit is None or self.is_structure(r.unit.unit_type))):
                anchor = P(r.pos.x, r.pos.y)
            radius = data.footprint_radius if data else 1.5
            addon = raw_name in ("Barracks", "Factory", "Starport")
            spots = [(s, None) for s in self.spot_list(ability, worker, anchor, radius, addon)]
            if not spots and self.race == "Protoss":
                pylons = [u for u in self.mine() if self.raw_name(u.unit_type) == "Pylon"]
                for pylon in sorted(pylons, key=lambda p: dist(p.pos, anchor)):
                    spots = [(s, None) for s in self.spot_list(ability, worker, P(pylon.pos.x, pylon.pos.y),
                                                               radius, False)]
                    if spots:
                        break
        if not spots:
            self.say(f"No room found for a {self.name(made)}")
            return
        self.placing = {"ability": ability, "worker": worker_tag, "spots": spots, "index": 0,
                        "made": made}
        self.say(f"Placing {self.name(made)}. {self.spot_words()}. "
                 "Control Down for the next spot, Enter builds, Escape cancels.")

    def spot_words(self):
        p = self.placing
        spot, _ = p["spots"][p["index"]]
        base = self.base_at(spot, 6)
        if base is not None and self.raw_name(p["made"]) in gd.TOWNHALLS:
            where = self.base_words(base)
        else:
            where = self.place_words(spot, near_base=False)
        return f"Spot {p['index'] + 1} of {len(p['spots'])}, {where}"

    def spot_list(self, ability, worker, anchor, radius, addon, most=20):
        odd = int(round(radius * 2)) % 2 == 1
        stuff = self.resources()
        halls = [u for u in self.mine(done=False) if self.raw_name(u.unit_type) in gd.TOWNHALLS]
        # Keep the mining side of a base free: not between its hall and its minerals.
        base = self.base_at(anchor, 10)
        line = None
        if base is not None:
            line = scan.Pt(sum(p.x for p in base.minerals + base.geysers) / len(base.minerals + base.geysers),
                           sum(p.y for p in base.minerals + base.geysers) / len(base.minerals + base.geysers))
        candidates = []
        seen = set()
        for r in range(3, 20):
            steps = max(8, r * 4)
            for k in range(steps):
                angle = 2 * math.pi * k / steps
                x = round(anchor.x + r * math.cos(angle)) + (0.5 if odd else 0)
                y = round(anchor.y + r * math.sin(angle)) + (0.5 if odd else 0)
                if (x, y) in seen:
                    continue
                seen.add((x, y))
                spot = P(x, y)
                if line is not None and dist(spot, line) < dist(base.spot, line) + 2:
                    continue
                if any(dist(spot, h.pos) < 2.5 + radius + 1.5 for h in halls):
                    continue             # a lane round town halls for the workers
                if all(dist(spot, s.pos) > 6 for s in stuff):
                    candidates.append(spot)
        good = self.query_spots(ability, candidates, worker.tag, all_good=True)
        if addon and good:
            depot = self.unit_data[self.by_name["SupplyDepot"]].ability_id
            room = self.query_spots(depot, [P(s.x + 2.5, s.y - 0.5) for s in good], worker.tag,
                                    all_good=True)
            keys = {(q.x, q.y) for q in room}
            good = [s for s in good if (s.x + 2.5, s.y - 0.5) in keys]
        # Spread them out: no two spots on top of each other.
        picked = []
        for s in good:
            if all(dist(s, q) >= radius * 2 for q in picked):
                picked.append(s)
            if len(picked) >= most:
                break
        return picked

    def _spot_move(self, step):
        p = self.placing
        p["index"] = (p["index"] + step) % len(p["spots"])
        self.say(self.spot_words())

    def do_spot_next(self):
        self._spot_move(1)

    def do_spot_prev(self):
        self._spot_move(-1)

    def do_place(self):
        p = self.placing
        spot, target = p["spots"][p["index"]]
        worker = self.by_tag.get(p["worker"]) or self.nearest_worker(spot)
        if worker is None:
            self.say("No worker to build with")
            self.placing = None
            return
        ok = (self.act(p["ability"], [worker.tag], target=target) if target
              else self.act(p["ability"], [worker.tag], pos=spot))
        if not ok:
            return           # the reason was said; the spot list stays
        mineral = self.nearest_mineral(spot)
        if self.race != "Zerg" and mineral:
            self.act(SMART, [worker.tag], target=mineral, queue_it=True, quiet=True)
        self.say(f"Building {self.name(p['made'])}, {self.spot_words().split(', ', 1)[1]}")
        self.placing = None

    def do_information(self):
        r = self.scanner.refresh_pick()
        if r is not None and r.unit is not None:
            self.say(self.information(r.unit))
        elif r is not None:
            self.say(f"{r.words}, {self.place_words(r.pos)}")
        elif self.selected:
            self.say(self.selection_words(self.selected))
        else:
            self.say("Nothing picked")

    def do_selection(self):
        self.say(self.selection_words(self.selected) if self.selected else "Nothing selected")

    # ---- keys

    def do_repeat(self):
        self.say(self.last_said or "Nothing said yet")

    def do_resources(self):
        c = self.obs.observation.player_common
        words = f"{c.minerals} minerals, {c.vespene} gas, supply {c.food_used} of {c.food_cap}"
        if self.blocked:
            words += ", blocked"
        self.say(words)

    def do_time(self):
        seconds = int(self.obs.observation.game_loop * LOOP_SECONDS)
        self.say(f"{seconds // 60} minutes {seconds % 60} seconds")

    def _in_production(self):
        making = {}
        for u in self.mine(done=False):
            for order in u.orders:
                made = self.makes.get(order.ability_id)
                if made and not self.is_structure(made):
                    making[made] = making.get(made, 0) + 1
        return making

    def do_units(self):
        kinds = {}
        for u in self.mine():
            if not self.is_structure(u.unit_type) and self.raw_name(u.unit_type) not in gd.QUIET:
                kinds[u.unit_type] = kinds.get(u.unit_type, 0) + 1
        words = [gd.count(n, self.name(t)) for t, n in sorted(kinds.items(), key=lambda kv: -kv[1])]
        larva = sum(1 for u in self.mine() if self.raw_name(u.unit_type) == "Larva")
        if larva:
            words.append(f"{larva} larva")
        making = self._in_production()
        if making:
            words.append("making " + ", ".join(gd.count(n, self.name(t)) for t, n in making.items()))
        self.say(". ".join(words) or "No units")

    def do_buildings(self):
        done, building = {}, []
        for u in self.mine(done=False):
            if not self.is_structure(u.unit_type) or self.raw_name(u.unit_type) in gd.QUIET:
                continue
            if u.build_progress < 1:
                building.append(f"{self.name(u.unit_type)} {int(u.build_progress * 100)} percent")
            else:
                done[u.unit_type] = done.get(u.unit_type, 0) + 1
        words = [gd.count(n, self.name(t)) for t, n in done.items()]
        if building:
            words.append("being built: " + ", ".join(building))
        self.say(". ".join(words) or "No buildings")

    def do_enemies(self):
        groups = {}
        for u in self.units:
            if u.alliance == ENEMY and self.raw_name(u.unit_type) not in gd.QUIET:
                key = (u.unit_type, self.where(u.pos), u.display_type == VISIBLE)
                groups[key] = groups.get(key, 0) + 1
        seen = [f"{gd.count(n, self.name(t))} {place}" for (t, place, vis), n in groups.items() if vis]
        remembered = [f"{gd.count(n, self.name(t))} {place}" for (t, place, vis), n in groups.items()
                      if not vis]
        words = []
        if seen:
            words.append("In sight: " + ", ".join(seen))
        if remembered:
            words.append("Last seen: " + ", ".join(remembered))
        self.say(". ".join(words) or "No enemies seen")

    def do_idle(self):
        n = self.obs.observation.player_common.idle_worker_count
        self.say(f"{n} idle {'worker' if n == 1 else 'workers'}")

    def do_mine(self):
        idle = [w for w in self.workers() if not w.orders]
        if not idle:
            self.say("No idle workers")
            return
        halls = [u for u in self.mine() if self.raw_name(u.unit_type) in gd.TOWNHALLS]
        minerals = self.minerals()
        if not halls or not minerals:
            self.say("No minerals to mine")
            return
        for w in idle:
            hall = min(halls, key=lambda h: dist(h.pos, w.pos))
            near = [m for m in minerals if dist(m.pos, hall.pos) < 12] or minerals
            self.act(SMART, [w.tag], target=min(near, key=lambda m: dist(m.pos, hall.pos)).tag)
        self.say(f"Sent {gd.count(len(idle), 'worker')} to mine")

    def do_worker(self):
        self.train(gd.WORKER[self.race])

    def do_supply(self):
        name = gd.SUPPLY[self.race]
        if self.race == "Zerg":
            self.train(name)
        else:
            self.build(name)

    def do_gas(self):
        gas_name = gd.GAS[self.race]
        halls = [u for u in self.mine() if self.raw_name(u.unit_type) in gd.TOWNHALLS]
        taken = [u for u in self.units if self.raw_name(u.unit_type) in gd.GAS.values()
                 or self.raw_name(u.unit_type).startswith(tuple(gd.GAS.values()))]
        geysers = [u for u in self.resources() if u.vespene_contents
                   and any(dist(u.pos, h.pos) < 12 for h in halls)
                   and not any(dist(u.pos, t.pos) < 1 for t in taken)]
        if not geysers:
            self.say("No free gas geyser at your bases")
            return
        geyser = min(geysers, key=lambda g: min(dist(g.pos, h.pos) for h in halls))
        worker = self.builder(geyser.pos)
        if worker is None:
            self.say("No worker free to build")
            return
        ability = self.unit_data[self.by_name[gas_name]].ability_id
        if self.act(ability, [worker.tag], target=geyser.tag):
            self.say(f"Building {gd.spoken(gas_name)}")

    def army(self):
        return [u for u in self.mine() if not self.is_structure(u.unit_type)
                and self.raw_name(u.unit_type) not in gd.NOT_ARMY]

    def do_army(self):
        army = self.army()
        if not army:
            self.say("No army")
            return
        kinds = {}
        for u in army:
            kinds[u.unit_type] = kinds.get(u.unit_type, 0) + 1
        what = ", ".join(gd.count(n, self.name(t)) for t, n in kinds.items())
        self.say(f"Army {self.where(centre(army))}: {what}")

    def do_attack(self):
        army = self.army()
        if not army:
            self.say("No army to attack with")
            return
        here = centre(army)
        known = [u for u in self.units if u.alliance == ENEMY and self.is_structure(u.unit_type)]
        if known:
            target = min(known, key=lambda u: dist(u.pos, here)).pos
        else:
            target = min(self.starts, key=lambda s: dist(s, here)) if self.starts else self.middle
        target = P(target.x, target.y)
        if self.act(ATTACK, [u.tag for u in army], pos=target):
            self.say(f"Army of {len(army)} attacking {self.where(target)}")

    def do_home(self):
        army = self.army()
        if not army:
            self.say("No army")
            return
        spot = P(self.home.x + (self.middle.x - self.home.x) * 0.08,
                 self.home.y + (self.middle.y - self.home.y) * 0.08)
        if self.act(MOVE, [u.tag for u in army], pos=spot):
            self.say(f"Army of {len(army)} coming home")

    # ---- menus

    def open_menu(self, title, entries):
        if not entries:
            self.say(f"{title}: nothing to choose")
            return
        self.menu, self.menu_title, self.menu_index = entries, title, 0
        self.say(f"{title}. {entries[0][0]}, 1 of {len(entries)}. Enter to choose, Escape to close.")

    def do_quick_build(self):
        """Ctrl+Shift+F: the mod picks the place."""
        entries = []
        for raw_name in gd.BUILD.get(self.race, []):
            if raw_name not in self.by_name:
                continue
            label = f"{gd.spoken(raw_name)}, {self.cost_words(raw_name)}"
            missing = self.needs(raw_name)
            if missing:
                label += f", {missing}"
            entries.append((label, lambda r=raw_name: self.build(r)))
        if self.race == "Terran":
            for addon, producer in gd.ADDONS.items():
                if addon in self.by_name:
                    entries.append((f"{gd.spoken(addon)} on a {gd.spoken(producer)}, "
                                    f"{self.cost_words(addon)}", lambda a=addon: self.build(a)))
        self.open_menu("Quick build", entries)

    def do_train_menu(self):
        have = {self.raw_name(u.unit_type) for u in self.mine()}
        entries, listed = [], set()
        for producer, units in gd.TRAIN.items():
            if producer not in have:
                continue
            for raw_name in units:
                if raw_name in listed or raw_name not in self.by_name:
                    continue
                listed.add(raw_name)
                data = self.unit_data[self.by_name[raw_name]]
                label = f"{gd.spoken(raw_name)}, {self.cost_words(raw_name)}"
                if data.food_required:
                    label += f", {data.food_required:g} supply"
                if data.require_attached:
                    label += ", needs a Tech Lab"
                missing = self.needs(raw_name)
                if missing:
                    label += f", {missing}"
                entries.append((label, lambda r=raw_name: self.train(r)))
        self.open_menu("Train", entries)

    def _menu_say(self):
        label = self.menu[self.menu_index][0]
        self.say(f"{label}, {self.menu_index + 1} of {len(self.menu)}")

    def do_menu_next(self):
        if self.menu is None:
            return
        self.menu_index = (self.menu_index + 1) % len(self.menu)
        self._menu_say()

    def do_menu_prev(self):
        if self.menu is None:
            return
        self.menu_index = (self.menu_index - 1) % len(self.menu)
        self._menu_say()

    def do_menu_first(self):
        if self.menu is None:
            return
        self.menu_index = 0
        self._menu_say()

    def do_menu_last(self):
        if self.menu is None:
            return
        self.menu_index = len(self.menu) - 1
        self._menu_say()

    def do_menu_do(self):
        if self.menu is None:
            return
        _, function = self.menu[self.menu_index]
        self.menu = None
        function()

    def do_menu_close(self):
        self.menu = None
        self.say(f"{self.menu_title} closed")


BATTLE_NET = r"C:\Program Files (x86)\Battle.net\Battle.net.exe"
FROM_MENUS = "--from-menus" in sys.argv   # started from a game lobby: no console, no questions


def adapt_difficulty(result):
    """Versus A.I.: a win makes the next A.I. one step harder, a loss one
    step easier, as the game's own Versus A.I. does (Very Easy to Elite)."""
    steps = DIFFICULTIES[:7]
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return
    now = saved.get("versus_difficulty", "Medium")
    n = steps.index(now) if now in steps else 2
    n = min(n + 1, 6) if result == sc.Victory else max(n - 1, 0) if result == sc.Defeat else n
    saved["versus_difficulty"] = steps[n]
    log(f"VERSUS AI difficulty {now} -> {steps[n]}")
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(saved, f, indent=1)
    except OSError:
        pass


def back_to_menus():
    """Start StarCraft II through Battle.net again, for its menus (the menu
    reader comes back with it)."""
    if not os.path.exists(BATTLE_NET):
        speak("Start StarCraft 2 from Battle.net to get back to the menus")
        return
    import subprocess
    subprocess.Popen([BATTLE_NET, "--exec=launch S2"], env=sc2api.clean_env(),
                     creationflags=0x00000008 | 0x00000200)
    log("MENUS started again through Battle.net")


def main():
    # While this runs, the menu reader leaves the game's keys to it.
    main.mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\StarCraft2AccessPlay")
    if sys.stdout is None:                    # no console (started from the menus)
        sys.stdout = open(os.devnull, "w")
    if FROM_MENUS and "--again" not in sys.argv:
        sys.argv.append("--again")
    try:
        choice = setup()
    except SystemExit:
        if FROM_MENUS:
            speak("The map was not found. Back to the menus.")
            back_to_menus()
        raise
    log(f"SETUP {choice}")
    print(f"{choice['race']} against {len(choice.get('computers') or [1])} A.I. "
          f"({choice['enemy']}, {choice['difficulty']}) on {choice['map']}.")
    try:
        game, player_id = start_game(choice)
    except sc2api.ApiError as e:
        print(e)
        speak(str(e))
        if FROM_MENUS:
            back_to_menus()
        else:
            input("Enter to close.")
        return
    print("In the game. Alt+Tab back here when it is over.")
    match = Match(game, player_id, choice)
    try:
        match.run()
    except (sc2api.ApiError, OSError, Exception) as e:
        log(f"STOPPED {type(e).__name__}: {e}")
        speak("The game has ended")
    finally:
        if choice.get("adaptive"):
            adapt_difficulty(getattr(match, "result", None))
        if FROM_MENUS:
            time.sleep(4)          # let "Victory!" be heard before the game closes
        game.close()
    if FROM_MENUS:
        speak("Back to the StarCraft 2 menus. They take a little while to start.")
        back_to_menus()
        return
    input("The game is over. Enter to close.")


if __name__ == "__main__":
    main()
