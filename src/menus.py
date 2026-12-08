"""StarCraft2 Access menu reader (no OCR).

Which screen is open comes from the game's Client API; what is on it comes
from menudata.py (the game's own strings, at measured places); which tab or
choice is selected, and which dialog is open, comes from small spots of the
window picture compared with known values. No text is read from the picture.

Keys (only while the game window is in front and a menu screen is open):
  Up / Down        previous / next row (the whole row is read)
  Left / Right     previous / next item
  Home / End       first / last item
  Tab / Shift+Tab  next / previous part of the screen (top bar, tabs, content,
                   a list, buttons, bottom bar)
  Page Up / Down   previous / next tab of the screen or dialog
  a letter         in a list (lobbies, replays, an open dropdown): next row
                   starting with it
  Enter            click the item (on a dropdown: open its list)
  Escape           in an open dropdown list: close it
  Ctrl+Shift+D     describe the item (the game's tooltip text)
  Ctrl+Shift+A     read everything on the screen
  Ctrl+Shift+S     say where you are again
  Ctrl+Shift+M     menu reader on / off (off: arrows and Enter go to the game)
  Ctrl+Shift+Q     quit StarCraft2 Access
In a match the Client API lists no menu screens, and the keys go to the game,
except the gameplay keys (memplay.py: the scanner on Page Up / Down with
Ctrl and Shift, the Ctrl+Shift status keys), which read the game's memory.
"""
import ctypes
import ctypes.wintypes
import os
import queue
import re
import sys
import threading
import time

import gamewin
import keys
import lobbies
import menudata
import mouse
from clientapi import ClientApi
from keyhook import KeyHook
from log import log
from speech import speak

VK_RETURN, VK_ESCAPE, VK_HOME, VK_END = 0x0D, 0x1B, 0x24, 0x23
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
VK_A, VK_D, VK_M, VK_Q, VK_S = 0x41, 0x44, 0x4D, 0x51, 0x53
VK_TAB, VK_PRIOR, VK_NEXT = 0x09, 0x21, 0x22   # Page Up / Page Down
VK_F4 = 0x73
LOBBY_START = "@UI/ScreenBattleLobby/StartButton"
# Off (the user, 2026-12-07): matches run in the official game, never restarted
# into a bot-API copy of it. The takeover code below is kept, unused.
TAKE_OVER_MATCHES = False
VERSUS_AI = "@UI/ScreenMultiplayer/VersusAIButton"
# Maps the Versus A.I. match is not played on: a battle royale and money maps.
ODD_MAP = re.compile(r"^BR:|\$|Infinite|Money|Fastest|Big Game Hunters", re.I)
PLAY_MUTEX = "Local\\StarCraft2AccessPlay"   # held by play mode (play.py) while it runs
# The lobby's choices as the bot API names them (same order as menudata's lists).
API_DIFFICULTIES = ["VeryEasy", "Easy", "Medium", "MediumHard", "Hard", "Harder", "VeryHard"]
API_BUILDS = ["RandomBuild", "Rush", "Timing", "Power", "Macro", "Air"]
GAME_CHECK = 1.0            # seconds between match result checks in a match
DIALOG_DELAY = 1.5          # a result or exit dialog takes this long to come up

TICK = 0.15                 # seconds between Client API checks
LOOK_EVERY = 1.0            # seconds between picture checks while nothing happens
AFTER_CLICK = (0.35, 0.9)   # picture checks after a click
AFTER_GAME_KEY = (0.3, 0.8) # ...and after a key that went on to the game
ROW_GAP = 14                # items closer than this (reference units) in height share a row
SETTLE = 2.0                # longest wait for a new screen's tabs to show before speaking
CHECKED = 75.0             # a checkbox brighter than this is ticked (ticked ~116, empty ~33)

ALWAYS = ("ScreenBackgroundSC2", "ScreenNavigationSC2", "ScreenForegroundSC2")
STARTING = ("ScreenLoading", "ScreenLoginUnified")   # the game is starting up

user32 = ctypes.windll.user32
user32.WindowFromPoint.argtypes = [ctypes.wintypes.POINT]
user32.WindowFromPoint.restype = ctypes.wintypes.HWND
user32.GetAncestor.argtypes = [ctypes.wintypes.HWND, ctypes.c_uint]
user32.GetAncestor.restype = ctypes.wintypes.HWND


def _pretty(screen_name):
    """"ScreenBattleLobby" -> "Battle Lobby"."""
    name = screen_name[6:] if screen_name.startswith("Screen") else screen_name
    name = re.sub(r"SC2$", "", name)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def _my_names():
    """Your Battle.net name(s): the game leaves a "<name>_<number>@<region>.lnk"
    in Documents\\StarCraft II for each account."""
    import glob
    import os
    folder = os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II")
    names = set()
    for path in glob.glob(os.path.join(folder, "*@*.lnk")):
        m = re.match(r"(.+)_\d+@\d+\.lnk$", os.path.basename(path))
        if m:
            names.add(m.group(1))
    return names


def _running(mutex_name):
    """True when the program holding this named mutex runs (play mode)."""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel32.OpenMutexW(0x00100000, False, mutex_name)   # SYNCHRONIZE
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return True
    return False


def _bare(label):
    """A game string without its markup ("<h/>Score Screen" -> "Score Screen")."""
    return re.sub(r"<[^>]*>", "", menudata.text(label)).strip()


class Modal:
    """A dialog the game answers to hotkeys: the reader lists its buttons and
    presses a button's hotkey for Enter. No position or picture is needed."""

    def __init__(self, kind, title, buttons, escape):
        self.kind, self.title = kind, title
        self.items = [menudata.Item(label, 0, 0, role="button", note=note, data=key)
                      for label, key, note in buttons]
        self.escape = escape        # hotkey Escape stands for
        self.index = 0
        self.opened = time.monotonic()
        self.seen_dim = False       # the menus behind it were seen dimmed

    def keys(self):
        return {ord(i.data) for i in self.items}


def _extra(screens):
    """Open screens that menudata does not describe (lobbies, score screen, ...)."""
    return [s for s in screens if s not in menudata.SCREENS and s not in ALWAYS]


class MenuReader:
    def __init__(self):
        self.enabled = True
        self.api = ClientApi()
        self.hwnd = None
        self.screens = None      # Client API screen names
        self.screen = None       # main screen (key into menudata.SCREENS)
        self.dialog = None       # open menudata.Dialog
        self.unknown_dialog = False
        self.listbox = None      # dropdown Item whose list is open
        self.slider = None       # slider Item being changed
        self.dialog_missed = 0   # looks in a row that did not find the open dialog
        self.state = None        # menudata.State the page shows (one campaign...)
        self.state_missed = 0
        self.last_click = 0.0
        self.view = None         # the Screen or Dialog whose items are shown
        self.page = None         # label of the selected sub-tab
        self.items = []
        self.rows = {}
        self.index = 0
        self.picture = None
        self.next_look = 0.0
        self.looks = []          # times for extra picture checks
        self.clicked = None      # item last clicked, to say whether it got selected
        self.pending = None      # (deadline, others) while a new view waits for its tabs
        self.lobby_slots = None  # [(y, is_ai, starts_team)] of the open lobby
        self.badge_seen = False  # the hidden lobby's "Return to lobby" badge was there
        self.map_search = 0      # counts map searches; an older one gives way
        self.sections = []       # [(name, kind)] of the parts of the screen, in order
        self.section_of = {}     # id(item) -> its section's number
        self.list_ids = set()    # ids of the items that are rows of a list
        self.say_status = False  # say the lobby list's status when the next fetch ends
        self.modal = None        # an answered-by-hotkey dialog: the match result, Confirm Exit
        self.result_said = False # this match's result was told
        self.next_game_check = 0.0
        self.my_names = _my_names()
        self.lobby_map = None    # the melee map the Melee chooser last found
        self.solo_warned = 0.0   # when Start Game in a lobby without an A.I. was warned about
        self.handing_over = False  # a lobby's game is being started with the gameplay keys
        self.play_active = False # play mode runs: its keys, not the reader's
        self.ingame = None       # memplay.MemMatch: the gameplay keys in the official game's match
        self.ingame_idle = 0.0   # since when menus show and the match clock stands still
        self.ingame_loop = 0
        self.commands = queue.Queue()
        self.running = True
        self.hook = KeyHook(self._on_key)
        lobbies.on_update(lambda: self.commands.put("lobbies"))

    def _on_list_row(self):
        """True when the focus is on a row of a list (lobbies, replays): letters jump there."""
        try:
            return id(self.items[self.index]) in self.list_ids
        except (IndexError, TypeError):
            return False

    # ---- keyboard (hook thread: decide fast, work elsewhere) ----

    def _on_key(self, vk, ctrl, shift, alt):
        if not gamewin.is_foreground(self.hwnd):
            return False
        if alt and not ctrl and vk == VK_F4:
            self.commands.put("exit_dialog")   # the game asks "Confirm Exit": read it
            return False
        ingame = self.ingame
        if ingame is not None and self.screens == [] and ingame.on_key(vk, ctrl, shift, alt):
            return True                        # a gameplay key in the match
        if ctrl and shift and not alt:
            command = {VK_M: "toggle", VK_Q: "quit", VK_A: "read_all", VK_S: "where",
                       VK_D: "describe"}.get(vk)
            if command:
                self.commands.put(command)
                return True
            return False
        modal = self.modal
        if modal is not None and self.enabled and not ctrl and not alt and not shift:
            command = {VK_LEFT: "m_prev", VK_UP: "m_prev", VK_RIGHT: "m_next",
                       VK_DOWN: "m_next", VK_HOME: "m_first", VK_END: "m_last",
                       VK_RETURN: "m_click", VK_ESCAPE: "m_escape"}.get(vk)
            if command:
                self.commands.put(command)
                return True
            if vk in modal.keys():
                self.commands.put(f"m_gone:{chr(vk)}")   # the user pressed its hotkey
            return False
        if self.play_active or self.handing_over:
            return False   # a match with the gameplay keys (play mode) is starting or on
        usable = self.enabled and not ctrl and not alt and bool(self.screens) and not self.unknown_dialog
        if (usable and shift and vk == VK_TAB and self.slider is None
                and self.listbox is None):
            self.commands.put("section_prev")
            return True
        active = usable and not shift
        command = None
        if active and self.slider is not None:
            command = {VK_LEFT: "slide_down", VK_DOWN: "slide_down", VK_RIGHT: "slide_up",
                       VK_UP: "slide_up", VK_HOME: "slide_min", VK_END: "slide_max",
                       VK_RETURN: "slide_done", VK_ESCAPE: "slide_done"}.get(vk)
        elif active:
            command = {VK_LEFT: "prev", VK_RIGHT: "next", VK_UP: "row_up", VK_DOWN: "row_down",
                       VK_HOME: "first", VK_END: "last", VK_RETURN: "click"}.get(vk)
            letter = 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A
            if vk == VK_ESCAPE and self.listbox is not None:
                command = "close_list"
            elif command is None and self.listbox is None and vk in (VK_TAB, VK_PRIOR, VK_NEXT):
                command = {VK_TAB: "section_next", VK_PRIOR: "tab_prev",
                           VK_NEXT: "tab_next"}[vk]
            elif command is None and letter and (self.listbox is not None or self._on_list_row()):
                command = f"letter:{chr(vk)}"   # jump to the next choice starting so
        if command:
            self.commands.put(command)
            return True
        self.commands.put("game_key")  # look again soon: the key may open something
        return False

    # ---- worker thread ----

    def run(self):
        speak("StarCraft 2 Access started")
        log("START menu reader (Client API, no OCR)")
        self.hook.start()
        while self.running:
            try:
                command = self.commands.get(timeout=TICK)
            except queue.Empty:
                command = None
            try:
                self._tick(command)
            except Exception as e:
                import traceback
                log(f"ERROR {type(e).__name__}: {e}\n{traceback.format_exc()}")
        self.hook.stop()
        log("STOP")

    def _tick(self, command):
        hwnd = gamewin.find_window()
        if hwnd != self.hwnd:
            self.hwnd = hwnd
            self.screens = self.screen = self.page = self.dialog = self.listbox = self.slider = None
            self.modal = None
            log(f"WINDOW {hwnd}")
        if not hwnd:
            return
        if command == "game_key":
            now = time.monotonic()
            self.looks += [now + d for d in AFTER_GAME_KEY]
            command = None
        self._check_screens()
        now = time.monotonic()
        if now >= self.next_game_check:
            self.next_game_check = now + GAME_CHECK
            playing = _running(PLAY_MUTEX)
            if playing != self.play_active:
                log(f"PLAY MODE {'on' if playing else 'off'}")
                self.play_active = playing
                if playing:
                    self.modal = None
            if self.screens == [] and not playing:   # in a match the game's menus started
                self._check_result()
            self._check_ingame(playing)
        due = [t for t in self.looks if t <= now]
        starting = any(s in STARTING for s in (self.screens or []))
        # In a match (no menu screens) the picture is the map: nothing to look at.
        if not starting and self.screens and (due or (now >= self.next_look and self.enabled)):
            self.looks = [t for t in self.looks if t > now]
            self._look()
        elif not self.screens:
            self.looks = [t for t in self.looks if t > now]
        if command:
            log(f"KEY {command}")
            self._do(command)

    def _check_ingame(self, playing):
        """The gameplay keys (memplay.py, from the game's memory) run while a
        match is on in this game: started when the game shows no menu screens,
        stopped when menus show and the match clock has stood still a while."""
        ingame = self.ingame
        if ingame is not None and not ingame.running:
            self.ingame = ingame = None
        if ingame is None:
            if self.screens == [] and not playing and self.hwnd:
                try:
                    import memplay
                    self.ingame = memplay.MemMatch(self._pid(self.hwnd), self.hwnd)
                    self.ingame.start()
                    self.ingame_idle = 0.0
                    log("INGAME gameplay keys on")
                except Exception as e:
                    import traceback
                    log(f"INGAME could not start: {e}\n{traceback.format_exc()}")
                    self.ingame = None
                    self.next_game_check = time.monotonic() + 10   # not again at once
            return
        if self.screens == [] or self.screens is None:
            self.ingame_idle = 0.0
            return
        try:
            loop = ingame.mem.loop()
        except Exception:
            loop = 0
        now = time.monotonic()
        if loop != self.ingame_loop:
            self.ingame_loop = loop
            self.ingame_idle = now
        elif self.ingame_idle and now - self.ingame_idle > 5:
            ingame.stop()
            self.ingame = None
            log("INGAME gameplay keys off (menus, the match clock stopped)")
        elif not self.ingame_idle:
            self.ingame_idle = now

    def _check_screens(self):
        screens = self.api.screens()
        if screens == self.screens:
            return
        log(f"SCREENS {screens}")
        old = self.screens
        self.screens = screens
        if screens and self.modal is not None and self.modal.kind == "result":
            self.modal = None        # the score screen or the menus came up
        if screens:
            self.result_said = False # the next match is told again
        if screens is None:
            self.modal = None
            return
        if not screens:
            if old:
                speak("In a match. Control Page Down for the scanner.")
            self.screen = self.page = self.dialog = self.listbox = self.slider = None
            self.unknown_dialog = False
            self.items = []
            return
        if any(s in STARTING for s in screens):
            # The game is loading or signing in: nothing to read yet, and its
            # dimmed picture is not a dialog.
            if not any(s in STARTING for s in (old or [])):
                speak("Loading")
            self.screen = self.page = self.dialog = self.listbox = self.slider = None
            self.unknown_dialog = False
            self.items = []
            return
        known = [s for s in screens if s in menudata.SCREENS]
        # A screen drawn over another (a lobby over Custom) is the one in use.
        main = next((s for s in known if menudata.SCREENS[s].covers), known[0] if known else None)
        others = _extra(screens)
        if main != self.screen or others != _extra(old or []):
            if main == "ScreenReplay" and self.screen != main:
                # Coming from another screen, the game shows the list from the top;
                # started on this screen, the reader cannot know where it is.
                menudata.place_replays(0 if self.screen else None)
            self.screen = main
            new_others = [o for o in others if o not in _extra(old or [])]
            self._look(force=True, others=new_others)

    # ---- what is on the screen ----

    def _look(self, force=False, others=()):
        """Take a picture, work out dialog, sub-tab and items, and say what changed."""
        self.next_look = time.monotonic() + LOOK_EVERY
        shot = gamewin.capture(self.hwnd)
        if shot is None:
            return
        _, self.picture = shot
        if self.handing_over:
            return   # the lobby's dropdowns are being read: their lists come and go
        if self.modal is not None:
            # Confirm Exit over the menus dims them; once they were dim and
            # are bright again, it was closed some other way (a mouse click).
            if self.modal.kind == "exit" and self.screens:
                dim = menudata.dimmed(self.picture)
                self.modal.seen_dim = self.modal.seen_dim or dim
                if self.modal.seen_dim and not dim:
                    log("MODAL exit closed")
                    self.modal = None
                    self.unknown_dialog = False
            return
        dialog = menudata.find_dialog(self.picture)
        if dialog is None and self.dialog is not None and self.dialog_missed < 1:
            # Missed once: a tooltip or a glint may be over it. Look again soon.
            self.dialog_missed += 1
            self.looks.append(time.monotonic() + 0.4)
            return
        self.dialog_missed = 0
        unknown = dialog is None and menudata.dimmed(self.picture)
        if dialog is not self.dialog:
            self.listbox = self.slider = None
        view = dialog or menudata.SCREENS.get(self.screen)
        view_changed = (force or view is not self.view or unknown != self.unknown_dialog
                        or self.pending is not None)
        if dialog is not None and dialog is not self.dialog:
            log(f"DIALOG {dialog.name}")
        if view_changed and self.pending is None:
            self.pending = (time.monotonic() + SETTLE, list(others))
        others = self.pending[1] if self.pending else others
        self.dialog, self.unknown_dialog, self.view = dialog, unknown, view
        page = None
        if view is not None and view.tabs:
            tab = menudata.selected(self.picture, view.tabs)
            page = tab.label if tab else (self.page if not view_changed else None)
            if page is None and view_changed and time.monotonic() < self.pending[0]:
                # The tabs are still sliding in: look again before saying anything.
                self.looks.append(time.monotonic() + 0.3)
                return
        state = menudata.find_state(self.picture, view, page)
        if (state is None and self.state is not None and not view_changed
                and page == self.page and self.state_missed < 1):
            self.state_missed += 1        # a tooltip or a glint: look again soon
            self.looks.append(time.monotonic() + 0.4)
            return
        self.state_missed = 0
        if (state is None and view is not None and view.states.get(page)
                and time.monotonic() - self.last_click < SETTLE):
            self.looks.append(time.monotonic() + 0.3)   # the page is still sliding in
            return
        self.pending = None
        page_changed = page != self.page
        state_changed = state is not self.state
        self.page, self.state = page, state
        if state is not None and state.refresh:
            state.refresh(state)
        current = self.items[self.index] if self.items and self.index < len(self.items) else None
        added = None
        if view is menudata.SCREENS["ScreenBattleLobby"] and self.listbox is None:
            slots = menudata.lobby_scan(self.picture)
            if self.lobby_slots and slots and len(slots) != len(self.lobby_slots):
                added = len(slots) - len(self.lobby_slots)
            if slots != self.lobby_slots:
                log(f"LOBBY slots {slots}")
            self.lobby_slots = slots
        elif view is not menudata.SCREENS["ScreenBattleLobby"]:
            self.lobby_slots = None
        self.items = self._build_items()
        badge = menudata.RETURN_TO_LOBBY in self.items
        new_badge, self.badge_seen = badge and not self.badge_seen, badge
        if new_badge and not (view_changed or page_changed or state_changed or unknown):
            speak("Your lobby is hidden; End goes to Return to lobby")
        if unknown and view_changed:
            log("DIALOG unknown")
            speak("A dialog is open that StarCraft 2 Access does not know yet. "
                  "Keys go to the game; Escape usually closes it.")
            return
        if view_changed or page_changed or state_changed:
            self._announce(view, page, announce_view=view_changed, others=others,
                           announce_page=view_changed or page_changed)
        elif added:
            # A slot came or went (Add A.I.): say the new last slot's row.
            if current in self.items:
                self.index = self.items.index(current)
            y = self.lobby_slots[-1][0] if self.lobby_slots else None
            row = [i for i in self.items if i.y == y and i.role == "dropdown"] if added > 0 else []
            speak(("Slot added: " + ", ".join(i.name for i in row)) if row else "Slot removed")
        elif current in self.items:
            self.index = self.items.index(current)
        if self.clicked is not None and self.clicked in self.items and self.clicked.group:
            item, self.clicked = self.clicked, None
            if self._is_selected(item):
                speak(f"{item.name} selected")

    def _announce(self, view, page, announce_view, others=(), announce_page=True):
        if self.listbox is not None:
            return
        fixed = set(map(id, menudata.NAV + menudata.FOREGROUND + (view.tabs if view else [])))
        content = [k for k, i in enumerate(self.items) if id(i) not in fixed]
        # A page with a map chooser (Melee, Arcade) starts on it: choosing the map comes first.
        chooser = [k for k in content if self.items[k].role == "maps"]
        self.index = chooser[0] if chooser else content[0] if content else 0
        words = []
        if announce_view:
            if view is not None:
                words.append(menudata.text(view.title))
            for other in others:
                words.append(_pretty(other))
            if view is None and not others and self.screens:
                words.append(", ".join(_pretty(s) for s in self.screens if s not in ALWAYS)
                             or "Menu")
        if page and announce_page:
            words.append(f"{menudata.text(page)} tab")
        if self.state is not None:
            words.append(menudata.text(self.state.title))
        if announce_view and menudata.RETURN_TO_LOBBY in self.items:
            words.append("Your lobby is hidden; End goes to Return to lobby")
        if self.items and not (page and not content):
            words.append(self._describe(self.items[self.index]))
        if self.clicked is not None and self.clicked.group in ("sub", "nav"):
            self.clicked = None  # "Versus", "Teams tab" already say it was selected
        log(f"VIEW {getattr(view, 'title', None)} page={page} "
            f"state={getattr(self.state, 'title', None)} items={len(self.items)}")
        speak(". ".join(words))
        if self.items:
            self._hover(self.items[self.index])

    def _build_items(self):
        """Items in reading order, in named sections: the top bar, the view's
        tabs (one row), the content in rows top to bottom (with a list, if the
        page has one, at its place), then the bottom bar."""
        sections = []   # (name, kind, items); kind: "rows", "tabs" or "list"
        if self.listbox is not None:
            sections.append((f"{self.listbox.name} list", "list",
                             menudata.choice_items(self.listbox)))
        elif not self.unknown_dialog:
            view = self.view
            covered = view is not None and getattr(view, "covers", False)
            if (self.dialog is None and not covered and self.screens
                    and "ScreenNavigationSC2" in self.screens):
                sections.append(("", "rows", menudata.NAV))   # not named: it says itself
            if view is not None:
                title = menudata.text(self.page or view.title)
                sections.append(("Tabs", "tabs", view.tabs))
                if view.extra:   # a list: one item per row, in its own order
                    sections.append((f"{menudata.text(view.title)} list", "list", view.extra()))
                page_items = self.state.items if self.state else view.pages.get(self.page, [])
                if any(callable(i.data) for i in page_items if i.role == "maps"):
                    lobbies.arcade_maps()   # fetch the Arcade map list before it is opened
                content = page_items + view.items
                page_list = view.lists.get(self.page)
                if page_list:
                    rows_of, list_y, list_name = page_list
                    sections += [(title, "rows", [i for i in content if i.sort_y < list_y]),
                                 (list_name, "list", rows_of()),
                                 ("Buttons", "rows", [i for i in content if i.sort_y >= list_y])]
                else:
                    sections.append(("Buttons" if view.extra else title, "rows", content))
            if self.dialog is None and self.screens and "ScreenForegroundSC2" in self.screens:
                sections.append(("", "rows", menudata.FOREGROUND))
            if (self.dialog is None and not covered and self.picture is not None
                    and menudata.lobby_badge(self.picture)):
                sections.append(("Hidden lobby", "rows", [menudata.RETURN_TO_LOBBY]))
        out, self.rows, row = [], {}, 0
        self.sections, self.section_of, self.list_ids = [], {}, set()
        for name, kind, section in sections:
            if not section:
                continue
            number = len(self.sections)
            self.sections.append((name, kind))
            if kind in ("tabs", "list"):
                # tabs: one row, in their order; a list: a row per item
                for item in section:
                    out.append(item)
                    self.rows[id(item)] = row
                    self.section_of[id(item)] = number
                    if kind == "list":
                        row += 1
                        if self.listbox is None:
                            self.list_ids.add(id(item))
                if kind == "tabs":
                    row += 1
                continue
            row_y = None
            ordered = []
            for item in sorted(section, key=lambda i: i.sort_y):
                if row_y is not None and item.sort_y - row_y > ROW_GAP:
                    row += 1
                if row_y is None or item.sort_y - row_y > ROW_GAP:
                    row_y = item.sort_y
                ordered.append((row, item.x, item))
            ordered.sort(key=lambda t: (t[0], t[1]))
            for r, _, item in ordered:
                out.append(item)
                self.rows[id(item)] = r
                self.section_of[id(item)] = number
            if ordered:
                row += 1
        return out

    def _is_selected(self, item):
        if not item.group or self.picture is None:
            return False
        if self.listbox is not None and self.listbox.role == "maps":
            return False   # the reader's own list: nothing on screen to look at
        if item.toggle:
            return menudata.lit(self.picture, item) > CHECKED
        group = [i for i in self.items if i.group == item.group]
        return menudata.selected(self.picture, group) is item

    def _short_state(self, item):
        """Name plus state, for the other items of a row."""
        if item.toggle:
            return f"{item.name} {'checked' if self._is_selected(item) else 'not checked'}"
        return f"{item.name} selected" if self._is_selected(item) else item.name

    def _describe(self, item, position=False):
        parts = [item.name]
        if item.role:
            parts.append("list" if item.role == "maps" else item.role)
        if item.toggle:
            parts.append("checked" if self._is_selected(item) else "not checked")
        elif item.track and self.picture is not None:
            parts.append(menudata.slider_value(self.picture, item))
        elif self._is_selected(item):
            parts.append("selected")
        if item.note:
            parts.append(item.note)
        text = ", ".join(parts)
        if position:
            number = self.section_of.get(id(item))
            if (self.listbox is None and number is not None
                    and self.sections[number][1] == "list"):
                # a list row counts within its list
                rows = [i for i in self.items if self.section_of.get(id(i)) == number]
                text += f", {rows.index(item) + 1} of {len(rows)}"
            else:
                text += f", {self.index + 1} of {len(self.items)}"
        return text

    def _section_name(self, item):
        number = self.section_of.get(id(item))
        return self.sections[number][0] if number is not None else ""

    # ---- commands ----

    def _do(self, command):
        if isinstance(command, tuple):
            if command[0] == "ready":
                self._ready(*command[1:])
            return
        if command == "lobbies":
            self._lobbies_updated()
            return
        if command == "exit_dialog":
            self._open_exit()
            return
        if command.startswith("m_"):
            self._modal_key(command)
            return
        if self.modal is not None and command in ("where", "read_all", "describe"):
            modal, item = self.modal, self.modal.items[self.modal.index]
            if command == "describe":
                speak(item.note or f"{item.name}: no description")
            elif command == "read_all":
                speak(". ".join([modal.title] + [f"{i.name}, button" for i in modal.items]))
            else:
                title = modal.title if modal.title[-1:] in "!?." else modal.title + "."
                speak(f"{title} {self._modal_item(position=True)}")
            return
        if command == "quit":
            speak("StarCraft 2 Access off")
            self.running = False
            return
        if command == "toggle":
            self.enabled = not self.enabled
            speak("Menu reader on" if self.enabled else "Menu reader off")
            return
        if command == "where":
            self._look()
            words = []
            if self.listbox is not None:
                words.append(f"{self.listbox.name} list")
            elif self.view is not None:
                words.append(menudata.text(self.view.title))
            elif self.screens:
                words.append(", ".join(_pretty(s) for s in self.screens if s not in ALWAYS))
            else:
                words.append("No menu screen")
            if self.page and self.listbox is None:
                words.append(f"{menudata.text(self.page)} tab")
            if self.items:
                words.append(self._describe(self.items[self.index], position=True))
            speak(". ".join(w for w in words if w))
            return
        if not self.items:
            speak("Nothing here yet")
            return
        if command == "describe":
            item = self.items[self.index]
            if isinstance(item.data, lobbies.Lobby):
                speak(item.data.details())
            else:
                speak(item.description or f"{item.name}: no description")
        elif command == "read_all":
            speak(". ".join(self._describe(i) for i in self.items))
        elif command in ("row_up", "row_down"):
            self._move_row(-1 if command == "row_up" else 1)
        elif command in ("section_next", "section_prev"):
            self._move_section(1 if command == "section_next" else -1)
        elif command in ("tab_next", "tab_prev"):
            self._switch_tab(1 if command == "tab_next" else -1)
        elif command in ("prev", "next", "first", "last"):
            n = len(self.items)
            self.index = {"prev": (self.index - 1) % n, "next": (self.index + 1) % n,
                          "first": 0, "last": n - 1}[command]
            self._hover(self.items[self.index])
            speak(self._describe(self.items[self.index], position=True))
        elif command == "close_list":
            self._close_list(say="closed")
        elif command.startswith("letter:"):
            letter, n = command[7:].lower(), len(self.items)
            # In a list on the screen (lobbies, replays) only its own rows count.
            same = self.section_of.get(id(self.items[self.index]))
            hits = [k % n for k in range(self.index + 1, self.index + 1 + n)
                    if self.items[k % n].name.lower().startswith(letter)
                    and (self.listbox is not None
                         or self.section_of.get(id(self.items[k % n])) == same)]
            if not hits:
                speak(f"Nothing starts with {letter.upper()}")
                return
            self.index = hits[0]
            self._hover(self.items[self.index])
            speak(self._describe(self.items[self.index], position=True))
        elif command == "click":
            self._click(self.items[self.index])
        elif command.startswith("slide_"):
            self._slide(command[6:])

    # ---- dialogs answered with hotkeys: the match result, Confirm Exit ----

    def _check_result(self):
        """In a match: when your result turns from Undecided to Victory or
        Defeat, the game shows its result dialog; read it."""
        game = self.api.game()
        if not game or game.get("isReplay"):
            return
        users = [p for p in game.get("players", []) if p.get("type") == "user"]
        me = next((p for p in users if p.get("name") in self.my_names), None)
        if me is None and len(users) == 1:
            me = users[0]
        result = (me or {}).get("result")
        if result in (None, "Undecided"):
            self.result_said = False
            return
        if self.result_said:
            return
        self.result_said = True
        title = {"Victory": _bare("@UI/ScoreScreen/Result_Victory"), "Defeat": "Defeat",
                 "Tie": "Tie"}.get(result, result)
        log(f"RESULT {result} for {me.get('name')!r}")
        self.modal = Modal("result", title, [
            (_bare("@UI/GameResultDialog/ScoreScreen"), "S", "shows the score screen"),
            (_bare("@UI/GameResultDialog/ConvertToReplay"), "W",
             "turns the match into a replay, to take over from an earlier moment"),
            (_bare("@UI/GameResultDialog/ReturnToGame"), "R", "goes on looking at the map"),
            (_bare("@UI/GameResultDialog/Quit"), "Q", "leaves the match; not on every result screen"),
        ], escape="R")
        speak(f"{title} {self._modal_item(position=True)}. Up and Down choose, Enter presses it")

    def _open_exit(self):
        """Alt+F4 (or Quit in the game menu): the game asks "Confirm Exit"."""
        self.modal = Modal("exit", _bare("@UI/ExitDialogTitle"), [
            (_bare("@UI/ExitDialog_Yes_Control"), "Y", "closes StarCraft II"),
            (_bare("@UI/ExitDialog_No_Control"), "N", "stays in the game"),
        ], escape="N")
        log("MODAL exit")
        speak(f"{self.modal.title}. {menudata.text('@UI/ExitDialogMessage')} "
              f"{self._modal_item(position=True)}")

    def _modal_item(self, position=False):
        modal = self.modal
        item = modal.items[modal.index]
        text = f"{item.name}, button"
        if position:
            text += f", {modal.index + 1} of {len(modal.items)}"
        return text

    def _modal_key(self, command):
        modal = self.modal
        if modal is None:
            return
        n = len(modal.items)
        if command.startswith("m_gone:"):
            log(f"MODAL {modal.kind} answered with {command[7:]}")
            self.modal = None
            return
        if command in ("m_prev", "m_next", "m_first", "m_last"):
            modal.index = {"m_prev": (modal.index - 1) % n, "m_next": (modal.index + 1) % n,
                           "m_first": 0, "m_last": n - 1}[command]
            speak(self._modal_item(position=True))
            return
        key = modal.items[modal.index].data if command == "m_click" else modal.escape
        item = next(i for i in modal.items if i.data == key)
        wait = modal.opened + DIALOG_DELAY - time.monotonic()
        if wait > 0:
            time.sleep(wait)   # the dialog may still be coming up
        if not gamewin.is_foreground(self.hwnd):
            speak("The game is not in front")
            return
        log(f"MODAL {modal.kind}: {item.name} ({key})")
        self.modal = None
        speak(item.name)
        keys.press(ord(key))
        if modal.kind == "exit" and key == "N":
            self.unknown_dialog = False
            self.looks += [time.monotonic() + d for d in AFTER_CLICK]

    # ---- a lobby's Start Game: the match with the gameplay keys ----

    def _lobby_start(self, start):
        try:
            self._lobby_start_now(start)
        except Exception as e:
            import traceback
            log(f"ERROR lobby start {type(e).__name__}: {e}\n{traceback.format_exc()}")
            speak("Something went wrong; it is in the log")
        finally:
            self.handing_over = False

    def _lobby_start_now(self, start):
        """One player against one A.I. on a melee map of this computer: the
        game is started through the bot API (play mode), with the lobby's
        settings, so the scanner and the other gameplay keys work. Any other
        lobby starts the normal way."""
        slots = self.lobby_slots or []
        if (len(slots) == 1 and not slots[0][1]
                and time.monotonic() - self.solo_warned > 20):
            # You alone: the match would end at once with a victory.
            self.solo_warned = time.monotonic()
            log("LOBBY START alone: warned")
            speak("There is no A.I. in this lobby, so the match would end at once. Add A.I. "
                  "adds one. Start Game again starts it anyway.")
            return
        settings, why = self._lobby_settings()
        if settings is None:
            log(f"LOBBY START normal: {why}")
            x, y = self._point(start)
            if not self._game_at(x, y):
                speak("Another window is in front of the game there")
                return
            if why:
                speak(f"Starting without the gameplay keys: {why}")
            mouse.click(x, y)
            return
        if settings["map"] is None:
            # The game opens the map file only when the match loads: start it,
            # find the map while it loads, then take over.
            x, y = self._point(start)
            if not self._game_at(x, y):
                speak("Another window is in front of the game there")
                return
            mouse.click(x, y)
            self._hand_over_when_loading(settings)
            return
        self._hand_over(settings)

    def _hand_over_when_loading(self, settings):
        import maplist
        import openmap
        maps = maplist.melee_maps()
        pid = self._pid(self.hwnd)
        until = time.monotonic() + 40
        while time.monotonic() < until:
            found = openmap.game_map(pid, maps)
            if found:
                log(f"LOBBY map open while loading: {found[0]}")
                # The game can only be left properly once the match runs.
                ready = time.monotonic() + 40
                while self.screens != [] and time.monotonic() < ready:
                    time.sleep(0.2)
                self._hand_over(dict(settings, map=found[0]))
                return
            time.sleep(0.3)
        log("LOBBY map: not found while loading")
        speak("The mod could not tell the map, so this match has no gameplay keys")

    def _hand_over(self, settings):
        log(f"START with play mode: {settings}")
        self._save_play(settings)
        def words(c):
            return f"{c['race']} A.I., {menudata.DIFFICULTIES[API_DIFFICULTIES.index(c['difficulty'])]}"
        computers = settings.get("computers") or [
            {"race": settings["enemy"], "difficulty": settings["difficulty"]}]
        against = "; ".join(words(c) for c in computers)
        if len(computers) > 1:
            against = f"{len(computers)} A.I.s, every player for themselves: {against}"
        speak(f"{settings['race']} against {against}, on {settings['map']}. "
              "StarCraft 2 restarts for the match.")
        self._launch_play()

    def _lobby_map_now(self):
        """The lobby's map when the Melee chooser found it. (The game opens
        the map file only when the match loads: then it is found there.)"""
        import maplist
        log(f"LOBBY map: chooser {self.lobby_map}")
        if not self.lobby_map:
            return None, {}
        return self.lobby_map, dict(maplist.melee_maps())

    def _pid(self, hwnd):
        user32.GetWindowThreadProcessId.argtypes = [ctypes.wintypes.HWND,
                                                    ctypes.POINTER(ctypes.wintypes.DWORD)]
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _lobby_settings(self):
        """(settings for play mode, None) or (None, why it cannot be used;
        "" when nothing needs saying: a game with other players)."""
        slots = self.lobby_slots or []
        humans = [s for s in slots if not s[1]]
        ais = [s for s in slots if s[1]]
        if not slots:
            return None, "the lobby's slots were not found"
        if len(humans) != 1:
            return None, ""          # other players: a normal match, as they expect
        if not ais:
            return None, "there is no A.I."
        if len(ais) > 1 and not all(s[2] for s in slots):
            # Blizzard's bot interface makes every game a free-for-all.
            return None, ("the A.I.s are on teams, and the mod's matches are every player "
                          "for themselves")
        name, maps = self._lobby_map_now()
        if name and name not in maps:
            return None, f"{name} is not a melee map"
        # No name: the map is found while the match loads.
        items = [i for i in menudata.SCREENS["ScreenBattleLobby"].items if i.role == "dropdown"]
        human_y = humans[0][0]

        def value(y, choices):
            box = next((i for i in items if i.y == y and i.choices == choices), None)
            if box is None:
                return None
            return box.value or self._read_value(box)

        computers = []
        for ai_y, _, _ in ais:
            difficulty = value(ai_y, menudata.DIFFICULTIES) or "Medium"
            build = value(ai_y, menudata.BUILDS) or menudata.BUILDS[0]
            computers.append({
                "race": value(ai_y, menudata.RACES) or "Random",
                "difficulty": API_DIFFICULTIES[menudata.DIFFICULTIES.index(difficulty)],
                "build": API_BUILDS[menudata.BUILDS.index(build)]})
        first = computers[0]
        return {"race": value(human_y, menudata.RACES) or "Random", "enemy": first["race"],
                "difficulty": first["difficulty"], "build": first["build"],
                "computers": computers, "map": name}, None

    # ---- Versus, A.I.: 1 v A.I. ----

    def _versus_ai_solo(self):
        """True when the Versus A.I. page has 1 v A.I. selected (the others
        have other players)."""
        if self.picture is None:
            return False
        modes = [i for i in self.items if i.group == "aimode"]
        chosen = menudata.selected(self.picture, modes)
        log(f"VERSUS AI mode: {chosen.label if chosen else None}")
        return chosen is not None and chosen.label == "1 v A.I."

    def _versus_ai_start(self):
        """The game's Versus A.I. match, started by the mod: your race from the
        tiles, a melee map of this computer at random, an A.I. of a random race.
        Its difficulty follows your results, as the game's does: a win makes
        the next A.I. one step harder, a loss one step easier."""
        try:
            import json
            import random
            import maplist
            import paths
            races = [i for i in self.items if i.group == "race"]
            chosen = menudata.selected(self.picture, races) if self.picture is not None else None
            race = chosen.label.rsplit("/", 1)[-1] if chosen else "Random"
            maps = [n for n, _ in maplist.melee_maps() if not ODD_MAP.search(n)]
            if not maps:
                speak("No melee maps are on this computer yet: the match starts without the "
                      "gameplay keys")
                self.handing_over = False
                play = next((i for i in self.items if i.label == "@UI/Play"), None)
                if play is not None:
                    mouse.click(*self._point(play))
                return
            try:
                with open(paths.data("play.json"), encoding="utf-8") as f:
                    last = json.load(f)
            except (OSError, ValueError):
                last = {}
            difficulty = last.get("versus_difficulty")
            if difficulty not in API_DIFFICULTIES:
                difficulty = "Medium"
            self._hand_over({"race": race, "enemy": "Random", "difficulty": difficulty,
                             "build": "RandomBuild", "map": random.choice(maps),
                             "adaptive": True, "versus_difficulty": difficulty})
        except Exception as e:
            import traceback
            log(f"ERROR versus ai {type(e).__name__}: {e}\n{traceback.format_exc()}")
            speak("Something went wrong; it is in the log")
        finally:
            self.handing_over = False

    def _read_value(self, box):
        """A lobby dropdown's value: open its list, see which row is lit, close it."""
        x, y = self._point(box)
        if not self._game_at(x, y):
            return None
        mouse.click(x, y)
        time.sleep(0.4)
        shot = gamewin.capture(self.hwnd)
        chosen = (menudata.selected(shot[1], menudata.choice_items(box))
                  if shot is not None else None)
        mouse.click(x, y)   # clicking the box again closes its list unchanged
        time.sleep(0.25)
        log(f"LOBBY value {box.name}: {chosen.label if chosen else None}")
        if chosen is not None:
            box.value = chosen.label
        return chosen.label if chosen else None

    def _save_play(self, settings):
        import json
        import paths
        path = paths.data("play.json")
        try:
            with open(path, encoding="utf-8") as f:
                kept = json.load(f).get("versus_difficulty")
        except (OSError, ValueError, AttributeError):
            kept = None
        if kept and "versus_difficulty" not in settings:
            settings = dict(settings, versus_difficulty=kept)   # Versus A.I.'s own level
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(settings, f, indent=1)
        except OSError as e:
            log(f"play.json not written: {e}")

    def _launch_play(self):
        """Close the menu game and start play mode (the same program) for the
        match; play mode starts the menus again when the match is over."""
        import paths
        import subprocess
        if paths.FROZEN:
            command = [sys.executable, "play", "--from-menus"]
        else:
            root = paths.ROOT
            python = os.path.join(root, ".venv", "Scripts", "pythonw.exe")
            command = [python, os.path.join(root, "src", "launcher.py"), "play", "--from-menus"]
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")   # its own unpacked copy
        hwnd = self.hwnd
        pid = self._pid(hwnd)
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x0001 | 0x00100000, False, pid)  # TERMINATE, SYNCHRONIZE
        if handle:
            # The menu game and the match game cannot share the screen: the
            # menu game is closed (Battle.net starts it again afterwards).
            # Properly, with Alt+F4 and the game's own Yes, so Battle.net
            # hears that you left the lobby or match: a game closed by force
            # stays "in a game" there for a while, and Create Lobby fails.
            gone = False
            if gamewin.is_foreground(hwnd):
                keys.combo([0x12], VK_F4)           # Alt+F4: "Are you sure...?"
                time.sleep(1.0)
                keys.press(ord("Y"))                # the dialog's Yes
                # Leaving a match takes the game up to half a minute.
                gone = kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 30000) == 0
            if not gone:
                log("LOBBY START menu game did not close itself: closed by force")
                kernel32.TerminateProcess(ctypes.c_void_p(handle), 0)
                kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 10000)
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            log(f"LOBBY START menu game {pid} closed{'' if gone else ' by force'}")
        subprocess.Popen(command, cwd=os.path.dirname(command[0]), env=env, close_fds=True,
                         creationflags=0x00000008 | 0x00000200)   # detached, own group
        log(f"LOBBY START play mode: {command}")

    # ---- sliders ----

    SLIDE_STEP = 0.05   # share of the track per Left/Right

    def _slide(self, how):
        item = self.slider
        if item is None:
            return
        if how == "done":
            self.slider = None
            speak(f"{item.name}, {self._slider_now(item)}, done")
            return
        share = self._slider_share(item)
        if share is None:
            speak("Cannot find the slider's knob")
            return
        lo, hi, _ = item.scale or (0, 100, "")
        # A slider with few values (1 to 11) moves one value a step, others 5%.
        step = 1.0 / (hi - lo) if hi - lo <= 20 else self.SLIDE_STEP
        target = {"down": share - step, "up": share + step, "min": 0.0, "max": 1.0}[how]
        target = min(1.0, max(0.0, target))
        x0, x1 = item.track
        from_x, to_x = x0 + share * (x1 - x0), x0 + target * (x1 - x0)
        if target in (0.0, 1.0):   # go a little past the end: the knob stops there
            to_x += -6 if target == 0.0 else 6
        left, top, width, height = gamewin.client_rect(self.hwnd)
        sx = lambda x: left + round(x / menudata.REF_W * width)  # noqa: E731
        sy = top + round(item.y / menudata.REF_H * height)
        if not (self._game_at(sx(from_x), sy) and self._game_at(sx(to_x), sy)):
            speak("Another window is in front of the game there")
            return
        mouse.drag(sx(from_x), sy, sx(to_x), sy)
        time.sleep(0.25)
        speak(self._slider_now(item))

    def _slider_share(self, item):
        shot = gamewin.capture(self.hwnd)
        if shot is None:
            return None
        self.picture = shot[1]
        return menudata.slider_knob(self.picture, item.y, *item.track)

    def _slider_now(self, item):
        self._slider_share(item)
        return menudata.slider_value(self.picture, item)

    def _click(self, item):
        if self.listbox is not None and self.listbox.role == "maps":
            self._choose_map(item)
            return
        if item.role == "maps":
            item.choices = item.data() if callable(item.data) else menudata.map_choices()
            if not item.choices:
                speak(f"{item.name}: the list is still coming from sc2arcade.com, "
                      "try again in a moment" if callable(item.data)
                      else f"{item.name}: no maps found on this computer")
                return
            self._open_list(item)
            return
        if isinstance(item.data, str) and item.data.startswith("goto:"):
            tab = next((t for t in (self.view.tabs if self.view else [])
                        if t.label == item.data[5:]), None)
            if tab is not None:
                self._click(tab)
            return
        if item is menudata.LOBBY_STATUS:
            self.say_status = True
            lobbies.refresh(force=True)
            speak("Updating the open lobbies")
            return
        if isinstance(item.data, lobbies.Lobby):
            self._choose_lobby(item)
            return
        if item.role == "slider":
            self.slider = item
            log(f"SLIDER {item.name}")
            speak(f"{item.name}, {self._slider_now(item)}. Left and Right change it, "
                  "Home and End go to the ends, Enter when done.")
            return
        if item in menudata.replay_rows() and not self._show_replay(item):
            return
        if TAKE_OVER_MATCHES and item.label == LOBBY_START and not self.handing_over:
            # One against one A.I.: the match is started with the gameplay keys.
            self.handing_over = True
            threading.Thread(target=self._lobby_start, args=(item,), name="lobbystart",
                             daemon=True).start()
            return
        if (TAKE_OVER_MATCHES and item.label == "@UI/Play" and self.page == VERSUS_AI
                and not self.handing_over
                and self._versus_ai_solo()):
            # Versus, A.I., 1 v A.I.: the same match, started with the gameplay keys.
            self.handing_over = True
            threading.Thread(target=self._versus_ai_start, name="versusai", daemon=True).start()
            return
        x, y = self._point(item)
        if not self._game_at(x, y):
            speak("Another window is in front of the game there")
            log(f"CLICK blocked {item.name!r} at {(x, y)}")
            return
        log(f"CLICK {item.name!r} at {(x, y)}")
        mouse.click(x, y)
        self.last_click = time.monotonic()
        if item.label == "@UI/MenuPanelQuit":   # Exit Game: the game asks "Confirm Exit"
            self._open_exit()
            return
        if self.listbox is not None:
            # A choice in an open list: the list closes and the box shows it.
            box = self.listbox
            box.value = item.label
            self.listbox = None
            self.items = self._build_items()
            self.index = self.items.index(box) if box in self.items else 0
            speak(f"{box.name}, {item.name}")
            return
        if item.role == "dropdown":
            time.sleep(0.35)
            if item.count_choices is not None:   # choices that differ (Mode): count rows
                shot = gamewin.capture(self.hwnd)
                item.choices = item.count_choices(shot[1], item) if shot is not None else None
                log(f"CHOICES {item.name}: {item.choices} rows={item.rows}")
            if not item.choices:
                mouse.click(x, y)   # close the game's list again
                speak(f"{item.name}: its list did not open, or its rows could not be counted")
                return
            self._open_list(item)
            return
        self.clicked = item
        now = time.monotonic()
        self.looks += [now + d for d in AFTER_CLICK]

    def _show_replay(self, item):
        """Scroll the replay list (one row per wheel notch) until `item` shows."""
        rows = menudata.replay_rows()
        n, shown = rows.index(item), menudata.REPLAY_ROWS_SHOWN
        top = menudata.replay_view["top"]
        if top is not None and top <= n < top + shown:
            want = top
        else:   # bring it to the top edge when going up, the bottom edge going down
            want = n if top is not None and n < top else max(0, n - shown + 1)
        if top == want:
            return True
        x, y = self._point(menudata.Item("", *menudata.REPLAY_LIST))
        if not self._game_at(x, y):
            speak("Another window is in front of the game there")
            return False
        if top is None:              # not known: go to the very top first
            mouse.wheel(x, y, len(rows))
            top = 0
        if want != top:
            mouse.wheel(x, y, top - want)
        menudata.place_replays(want)
        log(f"REPLAYS scrolled, top={want}")
        time.sleep(0.25)
        return True

    def _choose_map(self, item):
        """Close the chooser at once and search in the background, so the
        keys keep answering while the servers look for the map."""
        box = self.listbox
        self.listbox = None
        self.items = self._build_items()
        self.index = self.items.index(box) if box in self.items else 0
        name = menudata.map_name(item.label)
        clear = item.label in (menudata.CLEAR_SEARCH, menudata.CLEAR_ARCADE)
        arcade = box is not None and box.label == "Arcade maps"
        x, y = self._point(menudata.Item("", *menudata.MAP_SEARCH))
        rx, ry = self._point(menudata.Item("", *menudata.MAP_ROW_FIRST))
        if not (self._game_at(x, y) and self._game_at(rx, ry)):
            speak("Another window is in front of the game there")
            return
        speak("Clearing the search" if clear else f"{name}, searching")
        self.map_search += 1
        token = self.map_search
        threading.Thread(target=self._search_map,
                         args=(name, clear, x, y, rx, ry, token, box, arcade),
                         name="mapsearch", daemon=True).start()

    def _search_map(self, *args):
        try:
            self._search_map_now(*args)
        except Exception as e:
            import traceback
            log(f"ERROR map search {type(e).__name__}: {e}\n{traceback.format_exc()}")

    def _search_map_now(self, name, clear, x, y, rx, ry, token, box, arcade):
        """Type the map's name into the Melee (or Arcade) tab's search box,
        search, and select the first map the game finds; Create Lobby gets
        the focus."""
        log(f"MAP search {name!r}{' (arcade)' if arcade else ''}")
        page = self.page
        before = self._list_thumb()
        typed = self._type_search(x, y, "" if clear else name, clear)
        if typed is None:
            speak("Search was already clear" if clear else
                  "Could not type into the search box. Try again.")
            return
        if clear:
            speak("Search cleared, all games shown" if arcade else "Search cleared, all maps shown")
            return
        waited = self._wait_for_list(before, token)
        if waited is None:
            return                           # another map was chosen since
        found, picture = waited
        log(f"MAP found={found}")
        if (token != self.map_search or self.screen != "ScreenCustom" or self.dialog is not None
                or self.page != page):
            return                           # moved on meanwhile: leave it
        if not found:
            if not arcade:
                menudata.remember_map(name, False)
            speak(f"The game found no {'game' if arcade else 'map'} named {name}")
            return
        if not arcade:
            menudata.remember_map(name, True)
        self.lobby_map = None if arcade else name   # the map a lobby made next is on
        if not self._game_at(rx, ry):
            speak("Another window is in front of the game there")
            return
        mouse.click(rx, ry)
        time.sleep(0.3)
        shot = gamewin.capture(self.hwnd)
        if shot is not None:
            picture = shot[1]
        shown = menudata.map_rows_shown(picture)
        official = not arcade and menudata.blizzard_first(picture)
        log(f"MAP rows={shown} blizzard={official}")
        more = "15 or more" if shown >= menudata.MAP_ROWS_SHOWN else str(shown)
        if official:
            message = f"{name} selected, Blizzard's map"
        elif shown <= 1:
            message = f"{name} selected"
        elif arcade:
            message = f"{more} games match {name}; the first is selected"
        else:
            message = (f"{more} maps match {name}; the first is selected, a player-made map, "
                       "not Blizzard's")
        self.commands.put(("ready", box, menudata.CREATE_LOBBY, message))

    # ---- typing into the game's search boxes (Melee maps, Lobbies) ----

    def _list_thumb(self):
        shot = gamewin.capture(self.hwnd)
        return menudata.thumb(shot[1], *menudata.MAP_LIST_BOX) if shot is not None else None

    def _type_search(self, x, y, text, clear=False):
        """Click the search box at (x, y), empty it, type `text`, and press
        Enter: True. None when the box did not visibly change, so Enter is
        not pressed: if the typing went elsewhere (the chat), Enter would send it."""
        def box():
            pic = gamewin.capture(self.hwnd)
            return menudata.thumb(pic[1], *menudata.MAP_SEARCH_TEXT) if pic is not None else None

        def differ(a, b):
            return float(abs(a - b).mean()) if a is not None and b is not None else 0.0

        box_before = box()
        mouse.click(x, y)
        time.sleep(0.25)
        keys.press(keys.VK_END)
        keys.press(keys.VK_BACK, times=60, gap=0.005)
        time.sleep(0.15)
        box_empty = box()
        if not clear:
            keys.type_text(text)
            time.sleep(0.15)
        moved = differ(box_before, box_empty) if clear else differ(box_empty, box())
        log(f"SEARCH box change {moved:.1f}")
        if moved < 1.0:
            return None
        keys.press(keys.VK_RETURN)   # the list is searched (filtered) on Enter
        self.last_click = time.monotonic()
        return True

    def _wait_for_list(self, before, token):
        """The list empties while the servers search, then fills: wait until it
        has changed and stayed the same for a while (longer when still empty).
        (found, picture), or None when another search started meanwhile."""
        found, changed, prev, still, picture = False, False, None, 0, None
        for _ in range(48):
            time.sleep(0.25)
            if token != self.map_search:
                return None
            shot = gamewin.capture(self.hwnd)
            if shot is None:
                continue
            picture = shot[1]
            found = menudata.row_has_text(picture)
            now = menudata.thumb(picture, *menudata.MAP_LIST_BOX)
            if before is None or float(abs(now - before).mean()) > 3.0:
                changed = True
            still = still + 1 if prev is not None and float(abs(now - prev).mean()) < 1.0 else 0
            prev = now
            if (changed or still >= 8) and still >= (2 if found else 24):
                break
        return found, picture

    # ---- open lobbies (Custom, Lobbies tab) ----

    LOBBIES_PAGE = "@UI/ScreenCustomGames/LobbiesButton"

    def _on_lobbies_page(self):
        return (self.listbox is None and self.dialog is None and self.screen == "ScreenCustom"
                and self.page == self.LOBBIES_PAGE)

    def _lobbies_updated(self):
        """A new lobby list came in: rebuild the rows, keeping the focus on
        the same lobby; say when it has closed."""
        if not self._on_lobbies_page() or not self.items:
            return
        current = self.items[self.index] if self.index < len(self.items) else None
        self.items = self._build_items()
        if current in self.items:
            self.index = self.items.index(current)
            if current is menudata.LOBBY_STATUS and self.say_status:
                self.say_status = False
                speak(self._describe(current))
            return
        self.index = min(self.index, len(self.items) - 1)
        if current is not None and isinstance(current.data, lobbies.Lobby):
            speak(f"That lobby has closed or started. {self._describe(self.items[self.index], position=True)}")

    def _choose_lobby(self, item):
        """Type the lobby's map into the game's lobby filter, filter, and select
        the first lobby the game shows; Join Lobby gets the focus. In the
        background, so the keys keep answering meanwhile."""
        lobby = item.data
        x, y = self._point(menudata.Item("", *menudata.LOBBY_SEARCH))
        rx, ry = self._point(menudata.Item("", *menudata.MAP_ROW_FIRST))
        if not (self._game_at(x, y) and self._game_at(rx, ry)):
            speak("Another window is in front of the game there")
            return
        speak(f"{lobby.map}, finding it in the game's lobby list")
        self.map_search += 1
        token = self.map_search
        threading.Thread(target=self._search_lobby, args=(item, x, y, rx, ry, token),
                         name="lobbysearch", daemon=True).start()

    def _search_lobby(self, item, x, y, rx, ry, token):
        try:
            self._search_lobby_now(item, x, y, rx, ry, token)
        except Exception as e:
            import traceback
            log(f"ERROR lobby search {type(e).__name__}: {e}\n{traceback.format_exc()}")

    def _search_lobby_now(self, item, x, y, rx, ry, token):
        lobby = item.data
        log(f"LOBBY search {lobby.search!r} (host {lobby.host!r})")
        before = self._list_thumb()
        if self._type_search(x, y, lobby.search) is None:
            speak("Could not type into the lobby filter. Try again.")
            return
        waited = self._wait_for_list(before, token)
        if waited is None:
            return
        found, picture = waited
        log(f"LOBBY found={found}")
        if token != self.map_search or not self._on_lobbies_page():
            return
        if not found:
            speak(f"The game's list shows no lobby for {lobby.map} now: it may have started. "
                  "Enter on the list's first row updates the list")
            return
        if not self._game_at(rx, ry):
            speak("Another window is in front of the game there")
            return
        mouse.click(rx, ry)
        time.sleep(0.3)
        shot = gamewin.capture(self.hwnd)
        shown = menudata.map_rows_shown(shot[1] if shot is not None else picture)
        same = [l for l in (lobbies.entries() or []) if l.map == lobby.map]
        log(f"LOBBY rows={shown} same map={len(same)}")
        if shown <= 1:
            message = f"{lobby.map} lobby selected"
        else:
            message = (f"The game shows {shown} lobbies for {lobby.map}; the first is selected"
                       + (", it may be another host's" if len(same) > 1 else ""))
        self.commands.put(("ready", item, menudata.JOIN_LOBBY.label, message))

    def _ready(self, came_from, target_label, message):
        """A search found what was chosen: the button that goes on (Join
        Lobby, Create Lobby) gets the focus, unless the user has moved on
        from where they chose since."""
        here = self.items[self.index] if self.index < len(self.items) else None
        target = next((i for i in self.items if i.label == target_label), None)
        if target is None:
            speak(message)
        elif here is came_from:
            self.index = self.items.index(target)
            speak(f"{message}. {target.name}, button, Enter to use it")
        else:
            speak(f"{message}. {target.name} is the button below")

    def _open_list(self, box):
        self.listbox = box
        shot = gamewin.capture(self.hwnd)
        if shot is not None:
            self.picture = shot[1]
        self.items = self._build_items()
        chosen = (menudata.selected(self.picture, self.items)
                  if self.picture is not None and box.role != "maps" else None)
        self.index = self.items.index(chosen) if chosen in self.items else 0
        value = f", {chosen.name} selected" if chosen else f", {self.items[self.index].name}"
        log(f"LIST {box.name} chosen={chosen.name if chosen else None}")
        speak(f"{box.name} list{value}, {self.index + 1} of {len(self.items)}")
        self._hover(self.items[self.index])

    def _close_list(self, say=""):
        box = self.listbox
        if box is None:
            return
        if box.role != "maps":   # the map chooser is the reader's own list
            x, y = self._point(box)
            mouse.click(x, y)  # clicking the box again closes its list unchanged
        self.listbox = None
        self.items = self._build_items()
        self.index = self.items.index(box) if box in self.items else 0
        if say:
            speak(f"{box.name}, {say}")

    def _move_row(self, step):
        current = self.items[self.index]
        rows = sorted(set(self.rows.values()))
        pos = rows.index(self.rows[id(current)])
        target = rows[(pos + step) % len(rows)]
        members = [k for k, i in enumerate(self.items) if self.rows[id(i)] == target]
        self.index = members[0]   # the row's first item: the row is read in its order
        self._say_row(current)

    def _say_row(self, came_from=None, always_section=False):
        """Say the focused item, the rest of its row, and the section's name
        when the focus came into another section (the top bar, a list...)."""
        item = self.items[self.index]
        self._hover(item)
        members = [k for k, i in enumerate(self.items) if self.rows[id(i)] == self.rows[id(item)]]
        in_list = id(item) in self.list_ids
        focus = self._describe(item, position=in_list)
        rest = [] if in_list else [self._short_state(self.items[k])
                                   for k in members if k != self.index]
        words = ", ".join([focus] + rest)
        section = self._section_name(item)
        if section and self.listbox is None and (
                always_section or came_from is None
                or self.section_of.get(id(came_from)) != self.section_of.get(id(item))):
            words = f"{section}. {words}"
        speak(words)

    def _move_section(self, step):
        """Tab / Shift+Tab: the first item of the next or previous section."""
        if not self.sections:
            return
        current = self.items[self.index]
        number = self.section_of.get(id(current), 0)
        target = (number + step) % len(self.sections)
        first = [k for k, i in enumerate(self.items) if self.section_of.get(id(i)) == target]
        if not first:
            return
        self.index = first[0]
        self._say_row(current, always_section=True)

    def _switch_tab(self, step):
        """Page Up / Page Down: the previous or next tab of this screen or dialog."""
        tabs = self.view.tabs if self.view is not None else []
        if not tabs:
            speak("No tabs here")
            return
        now = next((t for t in tabs if t.label == self.page), None)
        target = tabs[(tabs.index(now) + step) % len(tabs)] if now else tabs[0]
        self._click(target)

    # ---- mouse ----

    def _point(self, item):
        left, top, width, height = gamewin.client_rect(self.hwnd)
        return (left + round(item.x / menudata.REF_W * width),
                top + round(item.y / menudata.REF_H * height))

    def _game_at(self, x, y):
        """True when the game window is what is under the screen point."""
        hit = user32.WindowFromPoint(ctypes.wintypes.POINT(x, y))
        return bool(hit) and user32.GetAncestor(hit, 2) == self.hwnd  # GA_ROOT

    def _hover(self, item):
        # Only in an open list, where it lights the row. Elsewhere the item's
        # tooltip would pop up and cover dialog titles and checkboxes.
        if self.listbox is None or self.listbox.role == "maps":
            return
        x, y = self._point(item)
        if self._game_at(x, y):
            mouse.move(x, y)


def already_running():
    """One reader at a time: a second one would answer every key twice."""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    main.mutex = kernel32.CreateMutexW(None, False, "Local\\StarCraft2Access")
    return kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS


def main():
    if already_running():
        log("Another copy is already running; this one stops")
        speak("StarCraft 2 Access is already running")
        return
    reader = MenuReader()
    try:
        reader.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
