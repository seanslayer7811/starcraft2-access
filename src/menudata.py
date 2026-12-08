"""What is on each StarCraft II front-end screen, and where.

Which screen is open comes from the game's Client API (clientapi.py). Labels
are the game's own strings (data/strings.json, made by tools/build_strings.py
from the game files); "@UI/..." names a string, anything else is said as is.

Positions are in reference units: the game window as a 1456 x 819 frame
(16:9; measured at 3840 x 2160). Items are listed in reading order.

group: items in one group are a set of tabs or choices; the one that is lit
up (brightest at its probe box) is the selected one. The probe box is
(dx, dy, w, h) around the item's centre, in reference units.
"""
import json
import os
from dataclasses import dataclass, field

import numpy as np

import paths

REF_W, REF_H = 1456, 819

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_strings = None


def text(label):
    """The game's string for "@key", tidied for speech."""
    global _strings
    if label.startswith("@"):
        if _strings is None:
            with open(paths.resource("data", "ui_strings.json"), encoding="utf-8") as f:
                _strings = json.load(f)
        label = _strings.get(label[1:], label[1:].rsplit("/", 1)[-1])
    if label.isupper() and len(label) > 3:
        small = {"Of", "The", "And", "To", "In", "A", "For", "On", "At"}
        words = label.title().split(" ")
        label = " ".join(w.lower() if n and w in small else w for n, w in enumerate(words))
    return (label.replace("1V1", "1v1").replace("2V2", "2v2").replace("3V3", "3v3")
            .replace("4V4", "4v4").replace("Co-Op", "Co-op"))


def tooltip(key):
    """A tooltip string split into (title, description): the game's tooltips
    start with the setting's name in white, then what it does."""
    import re
    raw = text("@" + key)
    raw = raw.replace("<n/>", "\n")
    m = re.match(r'\s*<c val="[0-9a-fA-F]+">(.*?):?</c>\s*(.*)', raw, re.S)
    title, body = (m.group(1), m.group(2)) if m else ("", raw)
    body = re.sub(r"<[^>]+>", "", body)
    body = re.sub(r"\s*\n\s*", ". ", body.strip()).replace("..", ".")
    return title.strip().rstrip(":"), body


@dataclass(eq=False)
class Item:
    label: str
    x: float
    y: float
    group: str = ""
    probe: tuple = None      # (dx, dy, w, h) for the lit check
    role: str = ""           # spoken after the label: "tab", "button", ...
    note: str = ""           # extra words, said after the role
    choices: list = None     # for a dropdown: its choices, top to bottom, when open
    help: str = ""           # "@key" of a tooltip, read with Ctrl+Shift+D
    toggle: bool = False     # a checkbox: lit = ticked
    order: float = None      # height to sort by, when not its real one
    track: tuple = None      # a slider: (x0, x1) of its knob's travel, reference units
    scale: tuple = None      # a slider: (lowest, highest, unit); default 0-100 percent
    rows: tuple = None       # a dropdown: (first row below the box, row height), when
                             # not the usual LIST_FIRST, LIST_ROW
    count_choices: object = None  # a dropdown whose choices vary: function(picture, item)
                                  # giving them, once its list is open
    data: object = None      # what a list row stands for (a lobbies.Lobby...)
    value: str = None        # a dropdown: the choice last picked through the reader

    @property
    def sort_y(self):
        return self.y if self.order is None else self.order

    @property
    def name(self):
        if self.label.startswith("tip:"):
            return tooltip(self.label[4:])[0]
        return text(self.label)

    @property
    def description(self):
        key = self.help or (self.label[4:] if self.label.startswith("tip:") else "")
        return tooltip(key)[1] if key else ""


# An open dropdown list: first choice this far below the box, one row each ROW.
LIST_FIRST, LIST_ROW = 33.5, 19.0


def choice_items(dropdown):
    """The rows of an open dropdown list."""
    first, step = dropdown.rows or (LIST_FIRST, LIST_ROW)
    return [Item(c, dropdown.x, dropdown.y + first + n * step, group="choice",
                 probe=(0, 0, 100, 10), role="")
            for n, c in enumerate(dropdown.choices)]


@dataclass(eq=False)
class Screen:
    title: str
    tabs: list = field(default_factory=list)      # sub-tab items (group "sub")
    pages: dict = field(default_factory=dict)     # sub-tab label -> items
    items: list = field(default_factory=list)     # items whatever the sub-tab
    extra: object = None                          # function giving items read from files
    covers: bool = False                          # drawn over the top bar and the screen under it
    states: dict = field(default_factory=dict)    # sub-tab label -> [State], see below
    lists: dict = field(default_factory=dict)     # sub-tab label -> (function giving rows,
                                                  # height the list starts at, its name)


@dataclass(eq=False)
class State:
    """One of several pages a sub-tab can show (the campaign list, one
    campaign...), told apart by saved pictures of spots on it: every
    (fingerprint name, box) of `prints` must match."""
    title: str
    prints: list
    items: list = field(default_factory=list)
    limit: float = 15.0
    refresh: object = None      # function(state): update labels read from files

    def score(self, bgra):
        return max(_difference(bgra, name, box) for name, box in self.prints)


def find_state(bgra, view, page):
    """The state of `page` that `view` shows now, or None."""
    states = view.states.get(page, []) if view is not None else []
    if not states:
        return None
    score, n = min((s.score(bgra), n) for n, s in enumerate(states))
    return states[n] if score <= states[n].limit else None


def plain(label):
    """A game string with its markup taken out: its pieces joined as sentences."""
    import re
    value = re.sub(r"</?n/?>", " ", text(label))
    pieces = [" ".join(re.sub(r"<[^>]+>", " ", p).split())
              for p in re.split(r'<s val="\w+">|</s>', value)]
    return ". ".join(p.rstrip(".") for p in pieces if p) + "."


_TITLE = (250, 262, 320, 24)          # the campaign's name on its page
_BACK = (236, 172, 280, 18)           # the "Back to ..." link above it


def _campaign_info(prefix, about=""):
    """A text item saying what the campaign page shows, read from the save
    file, and the play button (Continue or New Campaign); a campaign not
    started yet is described with the game's own words."""
    info = Item("", 360, 380)
    play = _btn("", 174, 546)

    def refresh(state):
        import campaigns
        said = campaigns.summary(prefix)
        started = said not in (None, "Not started")
        info.label = said if started else (plain(about) if about else "Not started")
        play.label = ("@UI/CampaignPanelContinue_Control" if started
                      else "@UI/CampaignPanelNewCampaign_Control")
        play.note = "plays the next mission" if started else "starts the first mission"
    return info, play, refresh


def _campaign_page(title, prefix, middle, back="@UI/CampaignPanel/BacktoCampaignSelection",
                   about="", prints=None, extra=(), video=None):
    info, play, refresh = _campaign_info(prefix, about)
    items = [_btn(back, 236, 172)]
    if video if video is not None else bool(about):
        items.append(_btn("@UI/CampaignPanel/StorySoFar", 174, 369, note="plays a video"))
    more = Item("@UI/CampaignPanel/More", 574, 546, role="dropdown", rows=(40.0, 20.0))
    items += [*extra, info, play, _btn(middle, 374, 546), more]

    def refresh_all(state):
        refresh(state)
        more.choices = (["New Campaign, starts over", "Load Saved Game", "Watch Cinematic",
                         "Story So Far"] if play.label.endswith("Continue_Control")
                        else ["Load Saved Game", "Watch Cinematic", "Story So Far"])
    return State(title, prints or [("campaign_" + prefix, _TITLE)], items=items,
                 refresh=refresh_all)


def _campaign_states():
    select = State("Campaign selection", [("campaign_select", (208, 138, 200, 14))], items=[
        _btn("@UI/WingsOfLiberty", 208, 400, note="Episode 1"),
        _btn("@UI/HeartOfTheSwarm", 560, 400, note="Episode 2"),
        _btn("@UI/LegacyOfTheVoid", 895, 400, note="Episode 3"),
        _btn("@UI/NovaCovertOps", 1247, 400, note="mission packs"),
    ])
    void_select = State("@UI/LegacyOfTheVoid", [("campaign_Void", _TITLE), ("back_campaign", _BACK)],
                        items=[
        _btn("@UI/CampaignPanel/BacktoCampaignSelection", 236, 172),
        _btn("@UI/LegacyOfTheVoidPrologue", 174, 430, note="Prologue"),
        _btn("@UI/LegacyOfTheVoid", 374, 430, note="Main story"),
        _btn("@UI/LegacyOfTheVoidEpilogue", 574, 430,
             note="Epilogue; locked until the main story is finished"),
    ])
    archives = "Master Archives"
    return [
        select,
        _campaign_page("@UI/WingsOfLiberty", "Liberty", "@UI/Challenge_Control"),
        _campaign_page("@UI/HeartOfTheSwarm", "Swarm", archives),
        void_select,
        _campaign_page("@UI/LegacyOfTheVoid", "Void", archives, back="@UI/CampaignPanel/BacktoVoid",
                       about="@UI/LegacyOfTheVoidDescription",
                       prints=[("campaign_Void", _TITLE), ("back_void", _BACK)]),
        _campaign_page("@UI/LegacyOfTheVoidPrologue", "VoidPrologue", archives,
                       back="@UI/CampaignPanel/BacktoVoid",
                       about="@UI/LegacyOfTheVoidPrologueDescription"),
        _campaign_page("@UI/NovaCovertOps", "Nova", archives,
                       extra=[_btn(f"Mission pack {n}", x, 262, note="shows that pack")
                              for n, x in ((1, 474), (2, 510), (3, 548))]),
    ]


def _tabs(*pairs, y=32 * 2):
    """Sub-tabs along the bar under the top bar."""
    return [Item(label, x, y, group="sub", probe=(0, 0, 34, 7), role="tab") for label, x in pairs]


def _btn(label, x, y, note=""):
    return Item(label, x, y, role="button", note=note)


def _races():
    """The race tiles on the Versus tabs (one choice shared by all of them)."""
    return [Item(f"@UI/ScreenMultiplayer/RaceButtons/{race}", x, 256, group="race",
                 probe=(0, -71, 100, 6), role="race")  # the tile's top border
            for race, x in (("Terran", 140), ("Zerg", 278), ("Protoss", 416), ("Random", 554))]


def _segments(group, pairs, y=370):
    """A bar of choices where the chosen one is drawn white."""
    return [Item(label, x, y, group=group, probe=(0, 0, 60, 10), role="choice") for label, x in pairs]


COMMANDERS = ["Raynor", "Kerrigan", "Artanis", "Swann", "Zagara", "Vorazun", "Karax", "Abathur",
              "Alarak", "Nova", "Stukov", "Fenix", "Dehaka", "Han and Horner", "Tychus", "Zeratul",
              "Stetmann", "Mengsk", "@UI/Random"]


def _commanders():
    """The Co-op commander portraits: two rows of ten, the last one Random."""
    out = []
    for n, name in enumerate(COMMANDERS):
        x = 100.8 + (n % 10) * 54.5
        y = 215.5 if n < 10 else 293.6
        out.append(Item(name, x, y, group="commander", probe=(0, -31, 40, 5), role="commander"))
    return out


def _coop_tabs():
    return [Item("@UI/ScreenCoopCampaign/Information", 114, 432, group="info", probe=(0, 0, 30, 8), role="tab"),
            Item("@UI/ScreenCoopCampaign/Units", 192, 432, group="info", probe=(0, 0, 30, 8), role="tab"),
            Item("@UI/ScreenCoopCampaign/Upgrades", 296, 432, group="info", probe=(0, 0, 40, 8), role="tab")]


def _coop_missions():
    return [*_commanders(), *_coop_tabs(),
            _btn("@UI/ScreenCoopCampaign/Customize", 170, 620),
            _btn("@UI/ScreenCoopCampaign/PlayPreview", 330, 620),
            _btn("@UI/ScreenCoopCampaign/Ready", 162, 720),
            _btn("@UI/ScreenCoopCampaign/MapSelectionPanel/RandomMap", 344, 720),
            menu("@UI/Difficulty_Heading", 528, 720, COOP_DIFFICULTIES)]


def _filters(search_key, *dropdowns):
    """The search box and filter menus above the map lists on the Custom tabs.
    dropdowns: (name, x, choices or None)."""
    return [Item(search_key, 300, 206, role="edit"),
            *[menu(name, x, 206, names) for name, x, names in dropdowns],
            Item("@UI/ScreenCustomGames/InfoTabs/Map", 868, 206, group="info", probe=(0, 0, 60, 10), role="tab"),
            Item("@UI/ScreenCustomGames/InfoTabs/Mod", 978, 206, group="info", probe=(0, 0, 60, 10), role="tab")]


LIST_NOTE = "the names in this list come from the servers and cannot be read yet"

# Choices of the game's menus, from its strings, in the order the game builds them.
LOBBY_FILTERS = ["@UI/ScreenCustomGames/Lobbies/LobbyListFilterAll",
                 "@UI/ScreenCustomGames/Lobbies/LobbyListFilterAllMelee",
                 "@UI/ScreenCustomGames/Lobbies/LobbyListFilterStandardMelee",
                 "@UI/ScreenCustomGames/Lobbies/LobbyListFilterModMelee",
                 "@UI/ScreenCustomGames/Lobbies/LobbyListFilterArcade"]
EXPANSIONS = ["@UI/ExpansionLevel/WingsOfLiberty", "@UI/ExpansionLevel/HeartOfTheSwarm",
              "@UI/ExpansionLevel/LegacyOfTheVoid"]
COOP_DIFFICULTIES = ["@UI/Difficulty01Campaign_Editor", "@UI/Difficulty02Campaign_Editor",
                     "@UI/Difficulty03Campaign_Editor", "@UI/Difficulty04Campaign_Editor"]
JOIN_LOBBY = Item("@UI/ScreenCustomGames/JoinButton", 172, 720, role="button",
                  note="joins the selected lobby")
CREATE_LOBBY = "@UI/ScreenCustomGames/CreateButton"
MELEE_PAGE = "@UI/ScreenCustomGames/MeleeButton"
GO_MELEE = "goto:" + MELEE_PAGE   # an item's data: Enter goes to that tab

# The Melee tab's map list: the first row under the search box, and where its
# name is written (reference units).
MAP_SEARCH = (300, 206)
MAP_ROW_FIRST = (300, 275)
MAP_ROW_TEXT = (110, 268, 420, 14)   # x, y, w, h of the first row's name
MAP_SEARCH_TEXT = (190, 206, 200, 12)  # centre x, y, w, h of the search box's text start (thumb)
MAP_LIST_BOX = (437, 466, 690, 400)  # centre x, y, w, h of the whole list (thumb)
CLEAR_SEARCH = "All maps, clears the search"


NOT_FOUND = ", not found last time"
_MAP_RESULTS = paths.data("map_search.json")   # name -> found by the game's search


def _map_results():
    try:
        with open(_MAP_RESULTS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def remember_map(name, found):
    results = _map_results()
    results[name] = bool(found)
    try:
        os.makedirs(os.path.dirname(_MAP_RESULTS), exist_ok=True)
        with open(_MAP_RESULTS, "w", encoding="utf-8") as f:
            json.dump(results, f)
    except OSError:
        pass


CLEAR_ARCADE = "All arcade games, clears the search"


def arcade_map_choices():
    """Names for the Arcade map chooser: the most played arcade maps of your
    region (sc2arcade.com), or None while that list is on its way."""
    import lobbies
    names = lobbies.arcade_maps()
    return [CLEAR_ARCADE] + names if names else None


def map_name(label):
    """The map name of a chooser entry (without the "not found" note)."""
    return label[:-len(NOT_FOUND)] if label.endswith(NOT_FOUND) else label


def map_choices():
    """Names for the Melee map chooser: the melee maps Battle.net has cached,
    A to Z; ones the game's search did not find last time come last."""
    import maplist
    try:
        names = [name for name, _ in maplist.melee_maps()]
    except Exception:
        names = []
    results = _map_results()
    missing = [n for n in names if results.get(n) is False]
    return ([CLEAR_SEARCH] + [n for n in names if results.get(n) is not False]
            + [n + NOT_FOUND for n in missing])


# ---------------------------------------------------------------- game lobby
# Its lists open below the box: first row 32.5 below it, one every 19.7.
LOBBY_ROWS = (32.5, 19.7)
RACES = ["Terran", "Zerg", "Protoss", "Random"]
HANDICAPS = ["50%", "60%", "70%", "80%", "90%", "100%"]
DIFFICULTIES = ["Very Easy", "Easy", "Medium", "Hard", "Harder", "Very Hard", "Elite"]
BUILDS = ["Any Build", "Full Rush", "Timing Attack", "Aggressive Push", "Economic Focus",
          "Straight to Air"]


def _frame_lines(bgra, x0, x1, y_from, y_to, level=120, share=0.95):
    """Heights (reference units) of the first two solid bright lines between
    y_from and y_to (either way), across x0..x1: an open list's frame."""
    H, W = bgra.shape[:2]
    c0, c1 = max(0, int(x0 / REF_W * W)), min(W, int(x1 / REF_W * W))
    a, b = int(y_from / REF_H * H), int(y_to / REF_H * H)
    step = 1 if b >= a else -1
    lines, last = [], None
    for yy in range(max(0, min(H - 1, a)), max(-1, min(H, b)), step):
        if float((bgra[yy, c0:c1, :3].max(axis=1) > level).mean()) > share:
            if last is None or abs(yy - last) > 3:
                lines.append(yy / H * REF_H)
            last = yy
            if len(lines) == 2:
                break
    return lines


def _modes(bgra, item):
    """The open Mode list's choices, by how many rows it has: 1V1, 2V2 ... and
    FFA (a 2-player map has 1V1 only)."""
    # The open list is framed by solid bright lines across its width: the
    # first two below the box are its top and bottom.
    lines = _frame_lines(bgra, item.x - 54, item.x + 56, item.y + 14, item.y + 240)
    n = int((lines[1] - lines[0]) / LOBBY_ROWS[1]) if len(lines) == 2 else 0
    if n <= 1:
        return ["1V1"] if n else None
    return [f"{k}V{k}" for k in range(1, n)] + ["FFA"]


def measure_list(bgra, item, names=None, half=30, reach=330):
    """An open game list under (or over) `item`, measured by its frame:
    (choices, (first row's offset from the box, row height)), or None.

    With `names` (the choices in the game's order) and a frame that fits
    them, the rows are named; otherwise they are counted: "Choice 1"..."""
    for sign in (1, -1):   # lists near the bottom of the screen open upwards
        lines = _frame_lines(bgra, item.x - half, item.x + half,
                             item.y + sign * 12, item.y + sign * reach)
        if len(lines) < 2:
            continue
        top, bottom = sorted(lines)
        height = bottom - top
        if height < 12:
            continue
        if names:
            step = height / len(names)
            if 13.0 <= step <= 30.0:
                return list(names), (top - item.y + step / 2, step)
        n = max(1, round(height / LIST_ROW))
        step = height / n
        return [f"Choice {k + 1}" for k in range(n)], (top - item.y + step / 2, step)
    return None


def _measured(names=None):
    """count_choices for a game list whose rows are measured when it opens.
    Falls back to `names` at the usual row places when no frame is found."""
    def count(bgra, item):
        found = measure_list(bgra, item, names)
        if found is None:
            item.rows = None
            return list(names) if names else None
        item.rows = found[1]
        return found[0]
    return count


def menu(label, x, y, names=None, note=""):
    """One of the game's small menus (filters, sort, difficulty...) as a dropdown.
    `names`: its choices in the game's order, where the game's strings give them."""
    if names is None and not note:
        note = "its choices are counted when it opens, not named"
    return Item(label, x, y, role="dropdown", note=note, count_choices=_measured(names))


def _lobby_dd(name, x, y, choices, order=None, note=""):
    return Item(name, x, y, role="dropdown", choices=choices, rows=LOBBY_ROWS, order=order,
                note=note)


# Settings on the right come after the slots, the buttons last (order = reading height).
LOBBY_FIXED = [
    _btn("@UI/ScreenBattleLobby/AddComputerButton", 1188, 86,
         note="adds a computer player to the next open slot"),
    _btn("@UI/ScreenBattleLobby/InvitePlayerButton", 1324, 86),
    _lobby_dd("Category", 999, 160, ["Archon", "Archon Co-op VS A.I.", "Melee", "Miscellaneous"],
              order=700),
    Item("Mode", 999, 199, role="dropdown", order=740, rows=LOBBY_ROWS,
         count_choices=lambda bgra, item: _modes(bgra, item)),
    _lobby_dd("Game Duration", 999, 239, ["Infinite", "5 Minutes", "15 Minutes", "25 Minutes",
                                         "30 Minutes", "45 Minutes", "60 Minutes"], order=780),
    _lobby_dd("Game Speed", 999, 279, ["Slower", "Slow", "Normal", "Fast", "Faster"], order=820),
    _lobby_dd("Locked Alliances", 999, 318, ["No", "Yes"], order=860),
    _lobby_dd("Game Privacy", 999, 358, ["Normal", "No Build Order", "No Match History"], order=900),
]
for _b, _x in (("@UI/ScreenBattleLobby/StartButton", 165), ("@UI/ScreenBattleLobby/MakePublic", 365),
               ("@UI/ScreenBattleLobby/CloseButton", 566)):
    LOBBY_FIXED.append(Item(_b, _x, 664, role="button", order=950))
LOBBY_FIXED[-1].note = ("leaves the lobby. Escape only hides it: Return to lobby is then "
                        "at the bottom left")

_lobby_cache = {}   # (kind, y) -> Item, so items stay the same objects between looks


def _bright_share(bgra, x0, x1, y, h=6, level=180):
    H, W = bgra.shape[:2]
    a = bgra[int((y - h / 2) / REF_H * H):int((y + h / 2) / REF_H * H),
             int(x0 / REF_W * W):int(x1 / REF_W * W), :3].max(axis=2)
    return float((a > level).mean()) if a.size else 0.0


def lobby_scan(bgra):
    """The slot items of the lobby on the picture: one row per filled slot.
    A filled slot has a handicap menu (its arrow at x 750); an A.I. also has
    a difficulty menu (arrow at x 409); "Team N" 42 above a slot starts a team."""
    slots, y = [], 140.0
    while y < 630:
        if _bright_share(bgra, 745, 755, y) > 0.3:
            # the arrow is ~4 high: take the brightest line near here
            best = max((y + d for d in (0, 1, 2, 3, 4)),
                       key=lambda yy: _bright_share(bgra, 745, 755, yy))
            ai = _bright_share(bgra, 404, 414, best) > 0.3
            header = _difference(bgra, "team_header", (90, best - 42, 36, 12)) < 15.0
            slots.append((round(best), ai, header))
            y = best + 25
        else:
            y += 2
    humans = sum(1 for _, ai, _ in slots if not ai)
    items, team, n_ai, n_human = [], 0, 0, 0
    for y, ai, header in slots:
        team += 1 if header or team == 0 else 0
        def make(kind, name, x, choices):
            key = (kind, y)
            item = _lobby_cache.get(key)
            if item is None:
                item = _lobby_cache[key] = _lobby_dd(name, x, y, choices)
            item.label = name
            return item
        if ai:
            n_ai += 1
            who = f"Team {team} A.I." + (f" {n_ai}" if sum(a for _, a, _ in slots) > 1 else "")
            items += [make("diff", f"{who} difficulty", 382, DIFFICULTIES),
                      make("race", "A.I. race", 467, RACES),
                      make("build", "A.I. build", 553, BUILDS),
                      make("hcap", "A.I. handicap", 723, HANDICAPS)]
        else:
            n_human += 1
            who = "Your" if humans == 1 else f"Team {team} player {n_human}"
            items += [make("race", f"{who} race", 553, RACES),
                      make("hcap", "Your handicap" if humans == 1 else "handicap", 723,
                           HANDICAPS)]
    screen = SCREENS["ScreenBattleLobby"]
    screen.items[:] = LOBBY_FIXED + items
    return slots


def lobby_badge(bgra):
    """True when a hidden lobby's "Return to lobby" badge is at the bottom left."""
    return _difference(bgra, "lobby_badge", (150, 784, 220, 34)) < 15.0


RETURN_TO_LOBBY = Item("Return to lobby", 150, 784, role="button", order=1000)


# ---------------------------------------------------------------- open lobbies
# The Lobbies tab: the mod's own list of the open lobbies (lobbies.py, from
# sc2arcade.com). Enter on one types its map into the game's lobby filter,
# filters, and selects the first lobby the game shows; Join Lobby is next.
LOBBY_SEARCH = (340, 206)
LOBBY_LIST_Y = 274
LOBBY_STATUS = Item("Open lobbies", 300, LOBBY_LIST_Y)
_lobby_items = {}   # lobby id -> Item, so rows stay the same objects between looks


def lobby_rows():
    """The status row, then one row per open lobby."""
    import lobbies
    found = lobbies.entries()
    LOBBY_STATUS.label = lobbies.status()
    rows, keep = [LOBBY_STATUS], {}
    for lobby in found or []:
        item = _lobby_items.get(lobby.id) or Item("", 300, LOBBY_LIST_Y)
        item.data, item.label = lobby, lobby.line()
        keep[lobby.id] = item
        rows.append(item)
    _lobby_items.clear()
    _lobby_items.update(keep)
    return rows


MAP_ROW_STEP, MAP_ROWS_SHOWN = 27.3, 15


def map_rows_shown(bgra):
    """How many rows of the map list show a name (up to the 15 it shows)."""
    x, y, w, h = MAP_ROW_TEXT
    n = 0
    while n < MAP_ROWS_SHOWN and row_has_text(bgra, (x, y + n * MAP_ROW_STEP, w, h)):
        n += 1
    return n


def blizzard_first(bgra):
    """True when the selected first map row has Blizzard's logo as its author
    (an official map, not a player's copy with a similar name)."""
    return _difference(bgra, "blizzard_author", (670, 275, 64, 14)) < 18.0


def row_has_text(bgra, box=MAP_ROW_TEXT, level=140, share=0.01):
    """True when a list row shows a name: some bright text pixels in it."""
    H, W = bgra.shape[:2]
    x, y, w, h = box
    x0, x1 = int(x / REF_W * W), int((x + w) / REF_W * W)
    y0, y1 = int(y / REF_H * H), int((y + h) / REF_H * H)
    area = bgra[y0:y1, x0:x1, :3].max(axis=2)
    return area.size > 0 and float((area > level).mean()) >= share

# ---------------------------------------------------------------- always there

NAV = [
    Item("@UI/ScreenNavigationSC2/HomeButton", 28, 24, group="nav", probe=(0, 0, 18, 30), role="tab"),
    Item("@UI/ScreenNavigationSC2/CampaignButton", 128, 24, group="nav", probe=(0, 0, 60, 30), role="tab"),
    Item("@UI/ScreenNavigationSC2/CooperativeButton", 254, 24, group="nav", probe=(0, 0, 50, 30), role="tab"),
    Item("@UI/ScreenNavigationSC2/MultiplayerButton", 366, 24, group="nav", probe=(0, 0, 60, 30), role="tab"),
    Item("@UI/ScreenNavigationSC2/CustomButton", 490, 24, group="nav", probe=(0, 0, 60, 30), role="tab"),
    Item("@UI/ScreenNavigationSC2/CollectionButton", 636, 24, group="nav", probe=(0, 0, 80, 30), role="tab"),
    Item("@UI/ScreenNavigationSC2/ReplayButton", 782, 24, group="nav", probe=(0, 0, 60, 30), role="tab"),
    _btn("Invite to party", 1357, 24),
    _btn("Profile", 1410, 37),
]

FOREGROUND = [
    Item("Chat box", 1040, 796, role="edit", note="turn the reader off with Ctrl+Shift+M to type"),
    _btn("Friends", 1288, 796, note="opens and closes the friends panel; names cannot be read yet"),
    _btn("Chat channels", 1326, 796),
    _btn("Game menu", 1366, 796, note="Options and Exit"),
]

# ---------------------------------------------------------------- screens

SCREENS = {
    "ScreenHome": Screen(
        title="@UI/ScreenNavigationSC2/HomeButton",
        items=[
            _btn("@UI/ScreenCoopCampaign/MutatorTitle", 252, 260),
            _btn("Tournament", 252, 320),
        ],
    ),
    "ScreenSingle": Screen(
        title="@UI/ScreenNavigationSC2/CampaignButton",
        tabs=_tabs(("@UI/ScreenCampaign/OfficialCampaignsButton", 106),
                   ("@UI/ScreenCoopCampaign/CustomButton", 198)),
        states={"@UI/ScreenCampaign/OfficialCampaignsButton": _campaign_states()},
    ),
    "ScreenCoopCampaign": Screen(
        title="@UI/ScreenNavigationSC2/CooperativeButton",
        tabs=_tabs(("@UI/ScreenCoopCampaign/StandardButton", 110),
                   ("@UI/ScreenCoopCampaign/MutatorButton", 208),
                   ("@UI/ScreenCoopCampaign/CustomButton", 300)),
        pages={
            "@UI/ScreenCoopCampaign/StandardButton": _coop_missions(),
            "@UI/ScreenCoopCampaign/MutatorButton": [
                *_commanders(), *_coop_tabs(),
                _btn("@UI/ScreenCoopCampaign/MutatorButton", 550, 432, note="this week's mutators"),
                _btn("@UI/ScreenCoopCampaign/ReadyMutator", 162, 720),
                menu("@UI/Difficulty_Heading", 528, 720, COOP_DIFFICULTIES),
            ],
            "@UI/ScreenCoopCampaign/CustomButton": _coop_missions(),
        },
    ),
    "ScreenMultiplayer": Screen(
        title="@UI/ScreenNavigationSC2/MultiplayerButton",
        tabs=_tabs(("@UI/ScreenMultiplayer/TrainingButton", 110),
                   ("@UI/ScreenMultiplayer/VersusAIButton", 180),
                   ("@UI/ScreenMultiplayer/TeamButton", 240),
                   ("@UI/ScreenMultiplayer/SoloButton", 302),
                   ("@UI/ScreenMultiplayer/TournamentButton", 398),
                   ("@UI/ScreenMultiplayer/TestingButton", 510)),
        pages={
            "@UI/ScreenMultiplayer/TrainingButton": [
                *_races(),
                *_segments("stage", [("@UI/TutorialStage1Number", 168), ("@UI/TutorialStage2Number", 344),
                                     ("@UI/TutorialStage3Number", 524)]),
                _btn("@UI/Play", 172, 720),
            ],
            "@UI/ScreenMultiplayer/VersusAIButton": [
                *_races(),
                *_segments("aimode", [("1 v A.I.", 140), ("Archon v A.I.", 282), ("2 v A.I.", 414),
                                      ("3 v A.I.", 548)]),
                _btn("@UI/Play", 172, 720),
            ],
            "@UI/ScreenMultiplayer/TeamButton": [
                *_races(),
                *_segments("mode", [("@UI/GameFilter/Archon", 282), ("@UI/GameFilter/TwoVTwo", 374),
                                    ("@UI/GameFilter/ThreeVThree", 474), ("@UI/GameFilter/FourVFour", 568)]),
                _btn("@UI/ScreenMultiplayer/RankedButton", 172, 720),
                _btn("@UI/ScreenMultiplayer/UnrankedButton", 382, 720),
                _btn("@UI/ScreenMatchmaking/MapVetoButtonShort", 558, 720),
            ],
            "@UI/ScreenMultiplayer/SoloButton": [
                *_races(),
                _btn("@UI/ScreenMultiplayer/RankedButton", 172, 720),
                _btn("@UI/ScreenMultiplayer/UnrankedButton", 382, 720),
                _btn("@UI/ScreenMatchmaking/MapVetoButtonShort", 558, 720),
            ],
            "@UI/ScreenMultiplayer/TournamentButton": [
                *_races(),
                _btn("@UI/ScreenTournament/JoinButton", 172, 720),
                _btn("@UI/ScreenTournament/ViewSchedule", 372, 720),
            ],
        },
    ),
    "ScreenCustom": Screen(
        title="@UI/ScreenNavigationSC2/CustomButton",
        tabs=_tabs(("@UI/ScreenCustomGames/LobbiesButton", 106),
                   ("@UI/ScreenCustomGames/MeleeButton", 184),
                   ("@UI/ScreenCustomGames/ArcadeButton", 260),
                   ("@UI/ScreenCustomGames/CustomCampaignButton", 358)),
        pages={
            "@UI/ScreenCustomGames/LobbiesButton": [
                Item("@UI/ScreenCustomGames/Lobbies/SearchText", 340, 206, role="edit",
                     note="choose a lobby in the list below instead: it is typed here for you"),
                menu("Game type filter", 686, 206, LOBBY_FILTERS),
                _btn("Refresh", 776, 206, note="refreshes the game's own list"),
                Item("@UI/ScreenCustomGames/InfoTabs/Map", 868, 206, group="info", probe=(0, 0, 60, 10), role="tab"),
                Item("@UI/ScreenCustomGames/InfoTabs/Mod", 978, 206, group="info", probe=(0, 0, 60, 10), role="tab"),
                JOIN_LOBBY,
                _btn("@UI/ScreenCustomGames/MapInfoButton", 382, 720),
                Item("Create a lobby", 600, 720, role="button", data=GO_MELEE,
                     note="goes to the Melee tab, to choose a map and create a lobby"),
            ],
            "@UI/ScreenCustomGames/MeleeButton": [
                *_filters("@UI/ScreenCustomGames/Melee/SearchText", ("Expansion", 578, EXPANSIONS),
                          ("Map source", 720, None)),
                Item("Melee maps", 172, 274, role="maps",   # x: Down goes on to Create Lobby
                     note="Enter chooses a map by name: it is typed into the search box "
                          "and the first map found is selected"),
                _btn("@UI/ScreenCustomGames/CreateButton", 172, 720),
                _btn("@UI/ScreenCustomGames/CreateModButton", 392, 720),
                _btn("@UI/ScreenCustomGames/MapInfoButton", 592, 720),
            ],
            "@UI/ScreenCustomGames/ArcadeButton": [
                *_filters("@UI/ScreenCustomGames/Arcade/SearchText", ("Genre", 578, None),
                          ("Sort", 720, None)),
                Item("Arcade maps", 172, 274, role="maps", data=arcade_map_choices,
                     note="the most played arcade maps; Enter chooses one by name: it is "
                          "typed into the search box and the first game found is selected"),
                _btn("@UI/ScreenCustomGames/CreateButton", 172, 720),
                _btn("@UI/ScreenCustomGames/AutoJoinButton", 364, 720,
                     note="joins an open lobby of the selected map, or offers to create one"),
                menu("Game mode", 528, 720),
                _btn("@UI/ScreenCustomGames/MapInfoButton", 710, 720),
            ],
            "@UI/ScreenCustomGames/CustomCampaignButton": [
                *_filters("@UI/ScreenCustomGames/CustomCampaigns/SearchText", ("Sort", 720, None)),
                Item("Custom campaigns", 154, 300, role="list", note=LIST_NOTE),
                _btn("@UI/ScreenCustomGames/CreateButton", 172, 720),
                menu("Campaign", 346, 720),
                _btn("@UI/ScreenCustomGames/MapInfoButton", 528, 720),
            ],
        },
        lists={"@UI/ScreenCustomGames/LobbiesButton": (lambda: lobby_rows(), LOBBY_LIST_Y,
                                                        "Open lobbies list")},
    ),
    "ScreenCollection": Screen(
        title="@UI/ScreenNavigationSC2/CollectionButton",
        tabs=_tabs(("@UI/ScreenCollection/FeaturedButton", 114),
                   ("@UI/ScreenCollection/SkinsButton", 196),
                   ("@UI/ScreenCollection/VoicePacksButton", 294),
                   ("@UI/ScreenCollection/EmojisButton", 412),
                   ("@UI/ScreenCollection/ConsoleSkinsButton", 518),
                   ("@UI/ScreenCollection/AugmentsButton", 622)),
    ),
    # A game lobby covers the screen it was opened from (both are listed).
    # The slots (players and A.I.s) are found on the picture: lobby_scan().
    "ScreenBattleLobby": Screen(
        title="Game lobby", covers=True,
        items=list(LOBBY_FIXED),
    ),
    "ScreenReplay": Screen(
        title="@UI/ScreenNavigationSC2/ReplayButton",
        extra=lambda: replay_rows(),
        items=[
            _btn("@UI/ScreenReplay/Load", 186, 720),
            _btn("@UI/ScreenReplay/CreateLobby", 398, 720),
            Item("@UI/CampaignPanel/More", 616, 720, role="dropdown",
                 choices=["Delete the replay", "Show in Folder", "Rename"], rows=(38.5, 19.0)),
        ],
    ),
}


# ---------------------------------------------------------------- dialogs
# The Client API does not list dialogs. Each known dialog is recognised by a
# saved picture of its title area (tools/fingerprint.py); any dialog dims the
# top bar, so an unknown one is at least noticed.

FINGERPRINTS = paths.resource("data", "fingerprints")


@dataclass(eq=False)
class Dialog(Screen):
    name: str = ""
    box: tuple = (0, 0, 0, 0)   # title area (x, y, w, h), reference units
    limit: float = 12.0         # largest thumbnail difference that still matches
    alt_box: tuple = ()         # a second spot (saved as <name>_2), for when a tooltip
                                # covers the title


def _dd(tip, x, y, choices, note=""):
    """A dropdown; tip is a tooltip key ("Sound/Quality" = UI/SoundOptionsTooltips/Quality,
    a bare name is a graphics one)."""
    if choices is None:   # choices the game makes up (devices, resolutions...): counted
        note = (note + "; " if note else "") + "its choices are counted when it opens, not named"
        return Item("tip:" + _tip(tip), x, y, role="dropdown", note=note,
                    count_choices=_measured(None))
    return Item("tip:" + _tip(tip), x, y, role="dropdown", choices=choices, note=note)


def _tip(tip):
    if "/" not in tip:
        return "UI/GraphicsOptionsTooltips/" + tip
    page, name = tip.split("/", 1)
    return f"UI/{page}OptionsTooltips/{name}"


def _cb(label, x, y):
    """A checkbox; label is a tooltip ("Sound/Reverb") or plain text ("=Show Timestamps")."""
    name = label[1:] if label.startswith("=") else "tip:" + _tip(label)
    return Item(name, x, y, role="checkbox", toggle=True, group="check:" + name, probe=(0, 0, 8, 8))


def _sl(tip, y, x0, x1, scale=None, note=""):
    """A slider; x0..x1 is where its knob's centre travels."""
    return Item("tip:" + _tip(tip), (x0 + x1) / 2, y, role="slider", track=(x0, x1), scale=scale,
                note=note)


_VOLUME = (991, 1111)
_SCROLL = (543, 773)
_COLORS = ["Default", "White", "Red", "Blue", "Teal", "Purple", "Yellow", "Orange", "Green",
           "Light Pink", "Violet", "Light Grey", "Dark Green", "Brown", "Light Green", "Dark Grey", "Pink"]


def _colors(prefix, x):
    names = [("SelfMinimap", 340), ("Self", 405), ("Ally", 471), ("Hostile", 537), ("Neutral", 603)]
    return [_dd(f"Color/OverrideColor{prefix}{name}Pulldown", x, y, _COLORS,
                note="color blind mode" if prefix else "")
            for name, y in names]


_LEVELS = ["@UI/GraphicsLevel/Low", "@UI/GraphicsLevel/Medium", "@UI/GraphicsLevel/High",
           "@UI/GraphicsLevel/Ultra"]
_INTERFACES = ["Default", "Pro 2020", "Split 1v1", "Streamlined", "WCS 3.0"]
_OPTION_TABS = [
    ("@UI/Graphics_Control", 86), ("@UI/Sound_Control", 138), ("@UI/Input_Control", 240),
    ("@UI/Gameplay_Control", 290), ("@UI/Color_Control", 340), ("@UI/Social_Control", 392),
    ("@UI/Language_Control", 444), ("@UI/Observer_Control", 494), ("@UI/Hotkeys_Control", 700),
]

DIALOGS = [
    Dialog(
        name="menu", title="@UI/MENU", box=(728, 226, 120, 22), alt_box=(728, 600, 240, 26),
        items=[_btn("@UI/MenuPanelOptions", 728, 270), _btn("@UI/MenuPanelHelp", 728, 322),
               _btn("@UI/MenuPanelTutorial", 728, 374), _btn("@UI/MenuPanelCredits", 728, 426),
               _btn("@UI/MenuPanelLogout", 728, 478), _btn("@UI/MenuPanelQuit", 728, 530),
               _btn("@UI/MenuPanelClose", 728, 600)],
    ),
    Dialog(
        name="options", title="@UI/Options", box=(728, 42, 200, 24), alt_box=(727, 760, 420, 26),
        tabs=[Item(label, 388, y, group="sub", probe=(-40, 0, 20, 14), role="tab")
              for label, y in _OPTION_TABS],
        pages={
            "@UI/Graphics_Control": [
                _dd("DisplayMode", 764, 154, ["@UI/Windowed", "@UI/WindowedFullscreen", "@UI/Fullscreen"]),
                _dd("RefreshRate", 1076, 154, None, note="greyed out in Windowed (Fullscreen)"),
                _dd("Resolution", 764, 194, None, note="greyed out in Windowed (Fullscreen)"),
                _sl("Gamma", 192, 1000, 1166),
                _cb("VerticalSync", 688, 224),
                _cb("Antialias", 1005, 225),
                _dd("GlueThemeLabelText", 764, 256, None, note="a long list; only the rows shown"),
                _cb("Teen", 688, 336),
                _dd("GraphicsQuality", 764, 412, _LEVELS + ["@UI/GraphicsLevel/Extreme"]),
                _dd("TextureQuality", 1084, 412, _LEVELS),
                _dd("ShaderDetail", 764, 462, _LEVELS),
                _dd("PostProcessingQuality", 1084, 462, _LEVELS),
                _dd("LightingQuality", 764, 500, _LEVELS),
                _dd("PhysicsQuality", 1084, 500, ["@UI/Off"] + _LEVELS[1:] + ["@UI/GraphicsLevel/Extreme"]),
                _dd("ShadowQuality", 764, 536, _LEVELS),
                _dd("Model", 1084, 536, ["@UI/GraphicsLevel/Low", "@UI/GraphicsLevel/High"]),
                _dd("TerrainQuality", 764, 572, _LEVELS),
                _dd("Portraits", 1084, 572, ["@UI/2D", "@UI/3D"]),
                _dd("ReflectionQuality", 764, 610, ["@UI/Off", "@UI/On"]),
                _dd("Movies", 1084, 610, ["@UI/GraphicsLevel/Low", "@UI/GraphicsLevel/High"]),
                _dd("EffectsQuality", 764, 646, _LEVELS),
                _dd("IndirectShadows", 1084, 646, ["@UI/Off", "@UI/On"]),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
            "@UI/Sound_Control": [
                _dd("Sound/OutputDevice", 709, 177, None, note="its choices are your sound devices"),
                _sl("Sound/MasterVolume", 166, *_VOLUME),
                _cb("Sound/Music", 840, 199), _sl("Sound/MusicVolume", 199, *_VOLUME),
                _cb("Sound/Reverb", 548, 212),
                _cb("Sound/MusicContinuous", 857, 227),
                _cb("Sound/Global", 548, 240),
                _dd("Sound/AltSoundtrack", 1072, 263, ["All", "StarCraft II", "StarCraft and Brood War"]),
                _cb("Sound/HeadphoneMode", 548, 267),
                _cb("Sound/Sound", 840, 297),
                _cb("Sound/Ambience", 857, 325), _sl("Sound/AmbienceVolume", 325, *_VOLUME),
                _cb("Sound/Effects", 857, 358), _sl("Sound/EffectsVolume", 358, *_VOLUME),
                _dd("Sound/Quality", 709, 384, _LEVELS[:3]),
                _cb("Sound/Errors", 874, 386),
                _dd("Sound/Movement", 1072, 421, ["None", "Move", "Move and Turn"]),
                _dd("Sound/SpeakerMode", 709, 428, None, note="greyed out"),
                _cb("Sound/UI", 857, 457), _sl("Sound/UIVolume", 457, *_VOLUME),
                _sl("Sound/Channels", 469, 627, 731, scale=(16, 128, "")),
                _cb("Sound/Voices", 857, 484), _sl("Sound/VoicesVolume", 484, *_VOLUME),
                _cb("Sound/Herds", 548, 503),
                _cb("Sound/Responses", 874, 511),
                _sl("Sound/AlertFadeVolume", 594, *_VOLUME),
                _cb("Sound/Subtitles", 548, 611),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
            "@UI/Input_Control": [
                _cb("Input/MouseOverrideSensitivity", 551, 155), _cb("Input/AltTabDisable", 884, 155),
                _sl("Input/MouseSensitivity", 182, *_SCROLL), _cb("Input/WinKeyDisable", 884, 182),
                _cb("Input/MouseWheelZoom", 551, 212),
                _cb("Input/ReduceMouseLag", 551, 239),
                _dd("Input/CursorConfine", 629, 297, ["Smart", "@UI/On", "@UI/Off"]),
                _sl("Input/CursorSize", 353, *_SCROLL),
                _cb("Input/MouseScrollEnabled", 551, 435),
                _sl("Input/MouseScrollSpeed", 492, *_SCROLL, note="greyed out unless Enable Mouse Scroll is on"),
                _sl("Input/KeyboardScrollSpeed", 552, *_SCROLL),
                _sl("Input/DragScrollSpeed", 611, *_SCROLL),
                _cb("Input/DragScrollInverted", 551, 652),
                _cb("Input/SmartPan", 551, 679),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
            "@UI/Gameplay_Control": [
                _cb("Gameplay/ShowAlerts", 551, 155),
                _dd("Gameplay/UnitStatus", 962, 181, ["Normal", "Targeting", "Selected", "Damaged", "Always"]),
                _cb("Gameplay/GridHint", 551, 182),
                _cb("Gameplay/ShowWorkerStatus", 551, 210),
                _cb("Gameplay/SimpleCommandCard", 551, 237),
                _dd("Gameplay/ControlGroupMode", 962, 246, ["Normal", "Hidden", "Unclickable", "Unassignable"]),
                _cb("Gameplay/ShowCurrentOrderModel", 551, 264),
                _cb("Gameplay/SelectAllConjoined", 551, 292),
                _dd("Gameplay/FlyerHelper", 962, 312, ["None", "Selected", "Always"]),
                _cb("Gameplay/SelectUncontrollable", 551, 319),
                _cb("Gameplay/ShowUnitPoints", 551, 346),
                _cb("Gameplay/AllowWindowRestore", 551, 373),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
            "@UI/Color_Control": [
                _cb("Color/TeamColoredLifeStatus", 551, 155), _cb("Color/ColorBlindMode", 883, 155),
                _cb("Color/AdditionalTeamColor", 551, 181),
                _sl("Color/TeamColorIntensity", 237, 547, 673, scale=(1, 11, "")),
                *_colors("", 629), *_colors("Blind", 960),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
            "@UI/Social_Control": [
                _cb("=Enable Mature Language Filter", 883, 155),
                _cb("=Show Timestamps", 883, 189),
                Item("Blocked friend requests", 680, 280, role="list", note="names cannot be read yet"),
                _cb("=Rejoin Channels on Login", 883, 284),
                _cb("=Show Blizzard channels in-game", 883, 319),
                _cb("=Show non-Blizzard channels in-game", 883, 349),
                _cb("=Auto-join Play Mode Chat", 883, 381),
                _cb("=Stay in Play Mode Chat", 883, 412),
                _btn("Unblock friend request", 767, 417),
                _cb("=Only allow friends to send me invites", 883, 505),
                _cb("=Only allow friends to send me messages", 883, 539),
                Item("Blocked communication", 680, 567, role="list", note="names cannot be read yet"),
                _cb("=Set status to Busy when playing a game", 883, 573),
                _cb("=Enable Players Near You List", 883, 607),
                _btn("Unblock communication", 767, 693),
            ],
            "@UI/Language_Control": [
                _dd("Language/SpeechLocale", 629, 179, None, note="the language list scrolls; only the rows shown"),
                _dd("Language/TextLocale", 629, 241, None, note="the language list scrolls; only the rows shown"),
                _cb("=Pick Game Server on Lobby Creation", 551, 367),
                _dd("Language/PreferredGameSite", 629, 431,
                    ["Best Match", "Eastern United States", "Central United States",
                     "Western United States", "Brazil", "Singapore"]),
                _btn("Reset game server latency", 737, 431),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
            "@UI/Observer_Control": [
                _dd("Observer/ObserverInterfaceLabelText", 629, 179, _INTERFACES),
                _cb("Observer/GameTooltips", 551, 213),
                _dd("Observer/ReplayInterfaceLabelText", 629, 315, _INTERFACES),
                _cb("Observer/ReplayTime", 551, 351),
                Item("@UI/RestoreDefaults", 1052, 90, role="button", order=700),
            ],
        },
        items=[_btn("@UI/OptionsDialogOk_Control", 618, 760), _btn("@UI/Cancel", 836, 760)],
    ),
    Dialog(
        name="hotkeys", title="@UI/Hotkeys", box=(727, 40, 200, 24), alt_box=(727, 775, 420, 26),
        tabs=[Item(label, 324, y, group="sub", probe=(0, 0, 20, 14), role="tab")
              for label, y in (("@UI/ScreenMultiplayer/RaceButtons/Protoss", 197),
                               ("@UI/ScreenMultiplayer/RaceButtons/Terran", 248),
                               ("@UI/ScreenMultiplayer/RaceButtons/Zerg", 297), ("Global", 347))],
        items=[_dd("Hotkey/HotkeyProfile", 324, 107, None, note="your hotkey profiles"),
               _cb("=Allow Toggle Conflicts", 465, 76),
               _btn("Restore Race Defaults", 1123, 77),
               Item("Units and structures", 620, 300, role="list",
                    note="a grid of pictures; hotkeys are not readable yet"),
               _btn("@UI/OptionsDialogOk_Control", 629, 775), _btn("@UI/Cancel", 825, 775)],
    ),
    Dialog(  # game menu > Help
        name="help", title="@UI/HelpMenuDialogTitle", box=(728, 32, 140, 20),
        alt_box=(728, 773, 180, 22),
        tabs=[Item(label, 310, y, group="sub", probe=(0, 0, 140, 14), role="tab")
              for label, y in (("@UI/HelpMenuDialogNavButton_Welcome", 97),
                               ("@UI/HelpMenuDialogNavButton_Controls", 148),
                               ("@UI/HelpMenuDialogNavButton_GameMechanics", 198),
                               ("@UI/HelpMenuDialogTechGlossary_Control_Unit/Category/ProtossUnits", 343),
                               ("@UI/HelpMenuDialogTechGlossary_Control_Unit/Category/TerranUnits", 393),
                               ("@UI/HelpMenuDialogTechGlossary_Control_Unit/Category/ZergUnits", 443),
                               ("@UI/HelpMenuDialogTechTree_Control_Prot", 492),
                               ("@UI/HelpMenuDialogTechTree_Control_Terr", 542),
                               ("@UI/HelpMenuDialogTechTree_Control_Zerg", 592))],
        pages={
            "@UI/HelpMenuDialogNavButton_Welcome": [
                _btn("@UI/HelpWelcomePanel_GoToOnlineGuide", 1086, 166, note="opens a web page"),
                _btn("@UI/HelpWelcomePanel_FindGroups", 1086, 397),
                _btn("@UI/HelpWelcomePanel_GoToSupportSite", 1086, 602, note="opens a web page"),
                _btn("@UI/HelpWelcomePanel_ManageAccount", 1086, 653, note="opens a web page"),
            ],
            **{label: [Item("Page", 850, 400, role="text",
                            note="pictures and text; not readable yet")]
               for label in ("@UI/HelpMenuDialogNavButton_Controls",
                             "@UI/HelpMenuDialogNavButton_GameMechanics",
                             "@UI/HelpMenuDialogTechGlossary_Control_Unit/Category/ProtossUnits",
                             "@UI/HelpMenuDialogTechGlossary_Control_Unit/Category/TerranUnits",
                             "@UI/HelpMenuDialogTechGlossary_Control_Unit/Category/ZergUnits",
                             "@UI/HelpMenuDialogTechTree_Control_Prot",
                             "@UI/HelpMenuDialogTechTree_Control_Terr",
                             "@UI/HelpMenuDialogTechTree_Control_Zerg")},
        },
        items=[_btn("Close", 728, 773)],
    ),
]


def slider_knob(bgra, y, x0, x1, above=5.0):
    """Where a slider's knob is, as a share of its track (0..1), or None.

    The knob stands above the track line; only it is bright a few units above
    the line, so the bright run there is the knob."""
    H, W = bgra.shape[:2]
    yy = int((y - above) / REF_H * H)
    lo, hi = int((x0 - 12) / REF_W * W), int((x1 + 12) / REF_W * W)
    row = bgra[max(0, yy - 1):yy + 2, max(0, lo):hi, :3].max(axis=2).mean(axis=0)
    if row.size == 0 or row.max() < 50:
        return None
    # Bright compared with the rest of the row: greyed-out sliders are dim all over.
    bright = np.nonzero(row > max(50.0, row.max() * 0.8))[0]
    # The longest run of bright pixels is the knob.
    runs = np.split(bright, np.nonzero(np.diff(bright) > 2)[0] + 1)
    knob = max(runs, key=len)
    x = (lo + knob.mean()) / W * REF_W
    return min(1.0, max(0.0, (x - x0) / (x1 - x0)))


def slider_value(bgra, item):
    """A slider's value as words, e.g. "50 percent" or "64"."""
    share = slider_knob(bgra, item.y, *item.track)
    if share is None:
        return "value not found"
    lo, hi, unit = item.scale or (0, 100, "percent")
    value = round(lo + share * (hi - lo))
    return f"{value} {unit}".strip()


def thumb(bgra, x, y, w, h):
    """A small grey picture of a box (reference units), 32 x 8."""
    H, W = bgra.shape[:2]
    x0, x1 = int((x - w / 2) / REF_W * W), int((x + w / 2) / REF_W * W)
    y0, y1 = int((y - h / 2) / REF_H * H), int((y + h / 2) / REF_H * H)
    box = bgra[y0:y1, x0:x1, :3].astype(np.float32).mean(axis=2)
    ys = np.linspace(0, box.shape[0] - 1, 8).astype(int)
    xs = np.linspace(0, box.shape[1] - 1, 32).astype(int)
    return box[ys][:, xs]


_saved = {}


def _difference(bgra, name, box):
    if name not in _saved:
        path = os.path.join(FINGERPRINTS, name + ".npy")
        _saved[name] = np.load(path) if os.path.exists(path) else None
    ref = _saved[name]
    if ref is None or not box:
        return 255.0
    return float(np.abs(thumb(bgra, *box) - ref).mean())


def fingerprint_difference(bgra, dialog):
    """How unlike the saved pictures the dialog's spots look now (0 = the same)."""
    return min(_difference(bgra, dialog.name, dialog.box),
               _difference(bgra, dialog.name + "_2", dialog.alt_box))


def find_dialog(bgra):
    best = min(DIALOGS, key=lambda d: fingerprint_difference(bgra, d))
    return best if fingerprint_difference(bgra, best) <= best.limit else None


def top_bar(bgra):
    """Brightness of the top bar's tab labels (they dim when a dialog is open)."""
    values = [lit(bgra, i) for i in NAV[1:7]]
    return sorted(values)[2]  # a middle one: not the selected tab, not a glint


def dimmed(bgra):
    return top_bar(bgra) < DIM_LEVEL


DIM_LEVEL = 40.0


REPLAY_ROW_FIRST, REPLAY_ROW, REPLAY_ROWS_SHOWN = 206.0, 38.2, 12
_replay_cache = {"at": 0.0, "items": []}


REPLAY_LIST = (428, 420)    # a point inside the replay list, for the mouse wheel
replay_view = {"top": None}  # first replay the list shows; None = not known


def replay_rows():
    """One item per replay, newest first, as the game lists them. Read from
    disk at most every 5 seconds. Only the 12 the list shows have a place on
    screen (see place_replays); the reader scrolls to the others."""
    import time
    import replays
    if time.monotonic() - _replay_cache["at"] > 5:
        old = {i.label: i for i in _replay_cache["items"]}   # keep the same objects
        rows = []
        for name, stamp in replays.newest_first():
            rows.append(old.get(name) or Item(name, 428, 0, probe=(0, -13, 600, 2), role="",
                                              note=replays.say_date(stamp)))
        _replay_cache.update(at=time.monotonic(), items=rows)
        place_replays(replay_view["top"])
    return _replay_cache["items"]


def place_replays(top):
    """Put the replays the list shows (from `top` on) where they are on screen."""
    replay_view["top"] = top
    for n, item in enumerate(_replay_cache["items"]):
        shown = top is not None and top <= n < top + REPLAY_ROWS_SHOWN
        item.y = REPLAY_ROW_FIRST + (n - top) * REPLAY_ROW if shown else -1000.0
        item.group = "replay" if shown else ""   # only shown rows can look selected


def all_items():
    out = list(NAV) + list(FOREGROUND)
    for screen in list(SCREENS.values()) + DIALOGS:
        out += screen.tabs + screen.items
        for page in screen.pages.values():
            out += page
    return out


def lit(bgra, item):
    """How lit up an item is (mean brightness of its probe box)."""
    import gamewin
    dx, dy, w, h = item.probe or (0, 0, 20, 8)
    value, _ = gamewin.spot(bgra, (item.x + dx) / REF_W, (item.y + dy) / REF_H, w / REF_W, h / REF_H)
    return value


def selected(bgra, items, margin=12.0):
    """The lit item of a group, or None when none stands out."""
    if not items:
        return None
    values = sorted(((lit(bgra, i), n) for n, i in enumerate(items)), reverse=True)
    if len(values) == 1 or values[0][0] - values[1][0] >= margin:
        return items[values[0][1]]
    return None
