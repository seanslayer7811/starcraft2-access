"""Enter and backslash menus in the official game, as in the other RTS mods.

The command card (the selected unit's buttons) is read from memory
(memreader.card); each button's name, tooltip, Standard hotkey and cost come
from data/buttons.json (the game's own string and hotkey tables, made with
tools/buildbuttons.py). A menu entry does what pressing that button does:
the mod presses the button's hotkey in the game, as you would.

  Enter          the scanner's pick: your unit or building is selected and
                 its buttons listed (train, build, research, abilities...);
                 an enemy: attack it, move there; a base, minerals or gas:
                 build a town hall or a refinery, mine, move there.
                 With nothing picked: the selection's buttons.
  Backslash      the worker nearest to the pick (or your main) is selected
                 and the buildings it can make are listed.
  In a menu      Up / Down, Home / End, Enter does it, Escape closes.
  Aiming         after a button that needs a target (Move, Attack, an
                 ability): pick it with the scanner and press Enter.
  Placing        Ctrl+Down / Up another spot, Enter builds (spots the game
                 refuses are skipped), Escape stops.
"""
import json
import math
import os
import time

import gamedata as gd
import keys
import mouse
import paths
from log import log

VK_ESCAPE, VK_F2 = 0x1B, 0x71
NAMED_KEYS = {"Escape": 0x1B, "Tab": 0x09, "Space": 0x20, "Backspace": 0x08, "Enter": 0x0D,
              "Delete": 0x2E, "Insert": 0x2D, "Home": 0x24, "End": 0x23, "PageUp": 0x21,
              "PageDown": 0x22, "Grave": 0xC0, "Minus": 0xBD, "Equals": 0xBB}
BUILD_KEYS = {"Terran": ("TerranBuild", "TerranBuildAdvanced"),
              "Protoss": ("ProtossBuild", "ProtossBuildAdvanced"),
              "Zerg": ("ZergBuild", "ZergBuildAdvanced")}
HALL = {"Terran": "CommandCenter", "Protoss": "Nexus", "Zerg": "Hatchery"}
# Footprint sides of buildings (the rest are 3 by 3).
SIDE = {"SupplyDepot": 2, "MissileTurret": 2, "SensorTower": 1, "Pylon": 2, "PhotonCannon": 2,
        "ShieldBattery": 2, "DarkShrine": 2, "SpineCrawler": 2, "SporeCrawler": 2,
        "CommandCenter": 5, "Nexus": 5, "Hatchery": 5, "Refinery": 3, "Assimilator": 3, "Extractor": 3}
ATTACK_ABILITIES = ("attack",)


def load_buttons():
    for path in (paths.resource("data", "buttons.json"), paths.data("buttons.json")):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    return {"buttons": {}, "units": {}, "costs": {}, "needs": {}}


def key_code(hotkey):
    """The virtual key of a hotkey as the game's tables write it ("S", "Escape", "F2")."""
    if not hotkey:
        return None
    k = hotkey.split(",")[0].strip()
    if len(k) == 1:
        return ord(k.upper()) if k.isalnum() else None
    if k in NAMED_KEYS:
        return NAMED_KEYS[k]
    if k[0] == "F" and k[1:].isdigit():
        return 0x6F + int(k[1:])
    return None


class CardMenus:
    """Mixed into memplay.MemMatch: uses self.mem, self.scanner, self.say,
    self.screen_point, self._camera_to, self.units, self.bases, self.home."""

    def _menus_init(self):
        self.buttons = load_buttons()
        self.menu = None          # {"title", "entries": [(label, action)], "index", "opened": game keys}
        self.pending = None       # aiming: {"keys": [vk...], "name"}
        self.placing = None       # {"keys", "kind", "spots", "index", "worker"}
        self.build_worker = None
        self.race = ""

    # ---- what the tables say

    def button(self, bid):
        """Name, tooltip and hotkey of a button; what one lacks is taken from its
        general form ("AttackWorker" from "Attack", "GatherProt" from "Gather")."""
        table = self.buttons["buttons"]
        b = dict(table.get(bid, {}))
        if all(k in b for k in ("name", "tip", "key")):
            return b
        base = bid
        for suffix in ("Worker", "Building", "Terr", "Prot", "Zerg", "Terran", "Protoss", "Structure"):
            if base.endswith(suffix) and len(base) > len(suffix):
                base = base[:-len(suffix)]
                for k, v in table.get(base, {}).items():
                    b.setdefault(k, v)
        return b

    def button_name(self, bid):
        return self.button(bid).get("name") or gd.spoken(bid)

    def tip(self, bid):
        return self.button(bid).get("tip", "")

    def kind_name(self, kind):
        return self.buttons["units"].get(kind) or gd.spoken(kind)

    def cost_words(self, bid, usable=True):
        cost = self.buttons["costs"].get(bid)
        words, short = [], []
        bar = self.mem.top_bar() or []
        try:
            minerals, gas = int(bar[0]), int(bar[1])
            used, cap = (int(x) for x in bar[4].split("/"))
        except (ValueError, IndexError, AttributeError):
            minerals = gas = used = cap = None
        if cost:
            m, g, s = cost
            if m:
                words.append(f"{m} minerals")
            if g:
                words.append(f"{g} gas")
            if s:
                words.append(f"{s:g} supply")
            if minerals is not None:
                if m > minerals:
                    short.append(f"{m - minerals} more minerals")
                if g > gas:
                    short.append(f"{g - gas} more gas")
                if s and s > cap - used:
                    short.append("more supply")
        text = ", ".join(words)
        if not usable:
            need = self.buttons["needs"].get(bid)
            text += (", " if text else "") + (f"can't: needs {self.kind_name(need)}" if need
                                              else "can't use it now")
        elif short:
            text += (", " if text else "") + "can't: needs " + " and ".join(short)
        return text

    def entry_label(self, bid, usable):
        label = self.button_name(bid)
        cost = self.cost_words(bid, usable)
        if cost:
            label += ", " + cost
        key = self.button(bid).get("key")
        if key:
            label += f", key {key}"
        tip = self.tip(bid)
        if tip:
            label += ". " + tip
        return label

    # ---- the game's keys and the card

    def press_keys(self, codes):
        for k, vk in enumerate(codes):
            if k:
                time.sleep(0.05)               # the game takes one key per frame or so
            keys.press(vk)

    def read_card(self, wait=0.0, differs_from=None):
        """The card, waiting up to `wait` seconds for it to differ from `differs_from`."""
        end = time.monotonic() + wait
        card = self.mem.card()
        while differs_from is not None and card == differs_from and time.monotonic() < end:
            time.sleep(0.04)
            card = self.mem.card()
        return card

    def wait_aiming(self, wait):
        """The card once the game waits for a target or a place (or after `wait` seconds)."""
        end = time.monotonic() + wait
        card = self.mem.card()
        while not self.aiming(card) and time.monotonic() < end:
            time.sleep(0.03)
            card = self.mem.card()
        return card

    @staticmethod
    def aiming(card):
        """The game waits for a target or a place: only Cancel is on the card."""
        return bool(card) and all(bid == "Cancel" for _, bid, _, _ in card)

    def card_entries(self, card, path):
        """Menu entries for the card's buttons; `path` = the keys that opened this card."""
        out = []
        for k, bid, ability, usable in card or []:
            if bid == "Cancel":
                continue
            vk = key_code(self.button(bid).get("key"))
            label = self.entry_label(bid, usable)
            if vk is None:
                label += ", no key known"
            out.append((label, lambda b=bid, v=vk, p=list(path): self.use_button(b, v, p)))
        return out

    def use_button(self, bid, vk, path):
        """Press a button's hotkey and see what the game does: a new card (a
        submenu), aiming (a target or a place), or done."""
        if vk is None:
            self.say(f"{self.button_name(bid)}: its key is not known")
            return
        before = self.mem.card()
        self.press_keys([vk])
        after = self.read_card(0.5, before)
        name = self.button_name(bid)
        old_ids = {b for _, b, _, _ in before or [] if not b.startswith("Cancel")}
        new_ids = {b for _, b, _, _ in after or [] if not b.startswith("Cancel")}
        if not self.aiming(after) and (after == before or old_ids & new_ids):
            self.say(name)                         # done (or the game said why not)
            self.menu = None
            return
        if self.aiming(after):
            self.press_keys([VK_ESCAPE])          # aimed later, when the target is picked
            if self.is_building_button(bid):
                self.menu = None
                self.start_placing(bid, path + [vk])
            else:
                self.menu = None
                self.pending = {"keys": path + [vk], "name": name}
                self.say(f"{name}: pick a target with the scanner and press Enter. Escape cancels.")
            return
        entries = self.card_entries(after, path + [vk])
        self.open_menu(name, entries, opened=True)

    def is_building_button(self, bid):
        if bid in gd.TOWNHALLS or any(bid in v for v in gd.BUILD.values()):
            return True
        return self.button_name(bid).startswith(("Build ", "Warp In ", "Mutate into ")) and \
            self.is_structure(bid)

    # ---- menus

    def open_menu(self, title, entries, opened=False):
        if not entries:
            self.say(f"{title}: nothing to do")
            if opened:
                self.press_keys([VK_ESCAPE])
            return
        self.menu = {"title": title, "entries": entries, "index": 0, "opened": opened}
        self.say(f"{title}. {self._menu_item()}")

    def _menu_item(self):
        m = self.menu
        label = m["entries"][m["index"]][0]
        return f"{label}, {m['index'] + 1} of {len(m['entries'])}"

    def do_menu_next(self):
        if self.menu:
            self.menu["index"] = (self.menu["index"] + 1) % len(self.menu["entries"])
            self.say(self._menu_item())

    def do_menu_prev(self):
        if self.menu:
            self.menu["index"] = (self.menu["index"] - 1) % len(self.menu["entries"])
            self.say(self._menu_item())

    def do_menu_first(self):
        if self.menu:
            self.menu["index"] = 0
            self.say(self._menu_item())

    def do_menu_last(self):
        if self.menu:
            self.menu["index"] = len(self.menu["entries"]) - 1
            self.say(self._menu_item())

    def do_menu_do(self):
        m = self.menu
        if not m:
            return
        label, action = m["entries"][m["index"]]
        self.menu = None
        action()

    def do_menu_close(self):
        if self.menu and self.menu.get("opened"):
            self.press_keys([VK_ESCAPE])       # back to the unit's own buttons
        self.menu = None
        self.say("Closed")

    # ---- selecting

    def select_unit(self, unit, wait_for=None, tries=3):
        """Left-click a unit of yours (the camera goes there first if need be),
        and check it was selected: its buttons (`wait_for`) or its name in the
        panel. A moving worker can be missed: it is clicked again where it is now."""
        self.card_ready()
        want = self.name(unit.unit_type)
        for attempt in range(tries):
            pos = self.mem.where_now(unit.tag)
            spot = self._bring(self._P(*pos) if pos else unit.pos)
            if spot is None:
                return False
            pos = self.mem.where_now(unit.tag)  # where it is after the camera moved
            if pos:
                spot = self.screen_point(self._P(*pos)) or spot
            before = self.mem.card()
            mouse.tap(*spot)
            end = time.monotonic() + (0.6 if wait_for else 0.3)
            while True:
                card = self.mem.card()
                if wait_for:
                    ok = card is not None and any(b in wait_for for _, b, _, _ in card)
                else:
                    sel = self.mem.selection()
                    ok = card != before and (not sel or sel.get("group") or sel.get("name") == want)
                if ok or time.monotonic() >= end:
                    break
                time.sleep(0.03)
            if ok:
                return True
            sel = self.mem.selection() or {}
            if not wait_for and sel.get("name") == want:
                return True                    # the same kind was selected already: same buttons
            log(f"MEMPLAY select {want}: missed (selected {sel.get('name')}), try {attempt + 1}")
        return False

    def card_ready(self):
        """The command card's frames found; one search more when not (yet)."""
        if self.mem.card() is None and not self.searching:
            self.mem.search()

    def _bring(self, pos):
        """Screen pixels of `pos`, moving the camera there when it is not on the screen."""
        spot = self.screen_point(pos)
        if spot is None:
            if not self._camera_to(pos):
                return None
            spot = self.screen_point(pos)
        return spot

    # ---- Enter on the scanner's pick

    def do_pick_menu(self):
        if self.pending is not None:
            self.apply_pending()
            return
        if self.placing is not None:
            self.do_place()
            return
        r = self.scanner.refresh_pick()
        if r is None:
            self.selection_menu()
        elif r.kind == "unit":
            self.own_menu(r)
        elif r.kind == "enemy":
            self.enemy_menu(r)
        else:
            self.place_menu(r)

    def selection_menu(self):
        self.card_ready()
        card = self.mem.card()
        sel = self.mem.selection()
        title = self.selection_words(sel) if sel else "Selection"
        if not card:
            self.say("Nothing picked and nothing selected")
            return
        self.open_menu(title, self.card_entries(card, []))

    def own_menu(self, r):
        u = r.unit
        if getattr(u, "planned", False):
            self.say(f"{self.describe(u)}. Its menu comes once it is started")
            return
        self.select_unit(u)
        if u.unit_type in gd.WORKERS:
            self.build_worker = u
        card = self.mem.card()
        entries = self.card_entries(card, [])
        entries.append(("Select all of this kind on the screen", lambda: self.select_all_kind(u)))
        entries.append(("Information", lambda: self.say(self.unit_information(u))))
        self.open_menu(r.words.split(",")[0], entries)

    def select_all_kind(self, u):
        pos = self.mem.where_now(u.tag)
        spot = self._bring(self._P(*pos) if pos else u.pos)
        if spot is None:
            return
        keys._send(vk=0x11)                    # Ctrl + click: every one of its kind on the screen
        mouse.tap(*spot)
        keys._send(vk=0x11, flags=keys.KEYEVENTF_KEYUP)
        time.sleep(0.2)

    def unit_information(self, u):
        sel = self.mem.selection()
        words = self.selection_words(sel, full=True) if sel and not sel.get("group") else self.name(u.unit_type)
        tip = self.tip(u.unit_type)
        return f"{words}. {tip}" if tip else words

    def selection_can(self, abilities):
        """The selection's card has a button using one of these abilities."""
        return any(a in abilities for _, _, a, _ in (self.mem.card() or []))

    def enemy_menu(self, r):
        entries = []
        if self.selection_can(ATTACK_ABILITIES):
            entries.append(("Attack it with the selection", lambda: self.click_at(r.pos, right=True, words="Attacking")))
        entries.append(("Attack it with the whole army",
                        lambda: self.army_click(r.pos, right=True, words="Army attacking")))
        entries += self.move_entries(r)
        entries.append(("Information", lambda: self.say(f"{r.words}. {self.tip(r.unit.unit_type)}".strip(". "))))
        self.open_menu(r.words.split(",")[0], entries)

    def move_entries(self, r):
        entries = [("Move the selection there", lambda: self.aimed(["Move"], r.pos, "Moving")),
                   ("Attack move the selection there", lambda: self.aimed(["Attack", "AttackWorker"], r.pos,
                                                                         "Attack moving")),
                   ("Attack move the army there", lambda: self.army_aimed(r.pos))]
        return entries

    def place_menu(self, r):
        entries = []
        workers = self.worker_kind()
        if r.kind == "base" and r.base is not None and self.hall_at(r.pos) is None:
            hall = HALL.get(self.race, "CommandCenter")
            entries.append((f"Build {self.kind_name(hall)} here, {self.cost_words(hall)}",
                            lambda: self.build_here(hall, r.pos, town_hall=True)))
        if r.kind == "resource" and r.key[0] == "gas" and self.building_at(r.pos, 1.0) is None:
            gas = gd.GAS.get(self.race, "Refinery")
            entries.append((f"Build {self.kind_name(gas)} here, {self.cost_words(gas)}",
                            lambda: self.build_here(gas, r.pos)))
        if r.kind == "resource" and self.selection_can(("SCVHarvest", "ProbeHarvest", "DroneHarvest")):
            entries.append(("Mine here with the selected workers",
                            lambda: self.click_at(r.pos, right=True, words="Mining")))
        if r.kind == "object" and r.unit is not None:
            entries.append(("Attack it with the selection",
                            lambda: self.aimed(["Attack", "AttackWorker"], r.pos, "Attacking")))
        entries += self.move_entries(r)
        if r.kind == "base" and workers:
            entries.append(("Send the nearest worker there", lambda: self.worker_there(r.pos)))
        self.open_menu(r.words.split(",")[0], entries)

    def worker_kind(self):
        return gd.WORKER.get(self.race)

    def nearest_worker(self, near, skip=()):
        ws = [u for u in self.mine() if u.unit_type in gd.WORKERS and u.unit_type != "MULE"
              and not getattr(u, "planned", False) and u.tag not in skip
              and u.tag not in self.missing]          # inside a gas building, say
        return min(ws, key=lambda w: math.hypot(w.pos.x - near.x, w.pos.y - near.y)) if ws else None

    def worker_there(self, pos):
        w = self.nearest_worker(pos)
        if w is None:
            self.say("No worker")
            return
        self.select_unit(w)
        self.click_at(pos, right=True, words="Worker sent")

    # ---- clicks with keys

    def click_at(self, pos, right=False, words=""):
        spot = self._bring(pos)
        if spot is None:
            self.say("Can't bring it on the screen")
            return False
        mouse.tap(*spot, right=right)
        if words:
            self.say(words)
        return True

    def key_of_ability(self, bids):
        """The hotkey of the first of these buttons that is on the card now."""
        card = self.mem.card() or []
        for _, bid, _, _ in card:
            if bid in bids:
                return key_code(self.button(bid).get("key"))
        return None

    def aimed(self, bids, pos, words):
        vk = self.key_of_ability(bids)
        if vk is None:
            self.say("The selection can't do that")
            return
        self.aim_with([vk], pos, words)

    def aim_with(self, codes, pos, words):
        """Bring `pos` on the screen, press the keys (the game then waits for a
        target), click there."""
        spot = self._bring(pos)
        if spot is None:
            self.say("Can't bring it on the screen")
            return False
        self.press_keys(codes)
        self.wait_aiming(0.4)
        mouse.tap(*spot)
        time.sleep(0.15)
        if self.aiming(self.mem.card()):
            self.press_keys([VK_ESCAPE])
            self.say("The game refused that target")
            return False
        if words:
            self.say(words)
        return True

    def army_click(self, pos, right, words):
        self.press_keys([VK_F2])               # the game's own "select army"
        time.sleep(0.15)
        self.click_at(pos, right=right, words=words)

    def army_aimed(self, pos):
        self.press_keys([VK_F2])
        time.sleep(0.15)
        self.aimed(["Attack", "AttackWorker"], pos, "Army attack moving")

    def apply_pending(self):
        p = self.pending
        r = self.scanner.refresh_pick()
        if r is None:
            self.say("Pick a target with the scanner first")
            return
        self.pending = None
        pos = r.pos
        if r.unit is not None:
            now = self.mem.where_now(r.unit.tag)
            if now:
                pos = self._P(*now)
        self.aim_with(p["keys"], pos, f"{p['name']}, {r.words.split(',')[0]}")

    def do_cancel(self):
        if self.placing is not None:
            self.placing = None
            self.say("Placing stopped")
        elif self.pending is not None:
            self.pending = None
            self.say("Cancelled")

    # ---- backslash: build with the nearest worker

    def do_build_menu(self):
        r = self.scanner.refresh_pick()
        near = r.pos if r is not None else self.home
        if near is None:
            self.say("Not ready yet")
            return
        basic, advanced = BUILD_KEYS.get(self.race, BUILD_KEYS["Terran"])
        tried = []
        while True:                            # a worker that moved off the click: the next nearest
            w = self.nearest_worker(near, skip=tried)
            if w is None:
                self.say("No worker to build with" if not tried else "Could not select a worker")
                return
            if self.select_unit(w, wait_for=(basic,), tries=2):
                break
            tried.append(w.tag)
            if len(tried) >= 3:
                self.say("Could not select a worker")
                return
        self.build_worker = w
        entries = []
        for bid in (basic, advanced):
            vk = key_code(self.button(bid).get("key"))
            if vk is None:
                continue
            before = self.mem.card()
            if not any(b == bid for _, b, _, _ in before or []):
                continue
            self.press_keys([vk])
            card = self.read_card(0.5, before)
            self.press_keys([VK_ESCAPE])
            if bid == basic:
                self.read_card(0.3, card)      # back on the worker's own buttons for the next
            for k, b, ability, usable in card or []:
                if b == "Cancel":
                    continue
                v = key_code(self.button(b).get("key"))
                if usable:
                    action = (lambda b=b, path=[vk, v]: self.start_placing(b, path))
                else:
                    action = (lambda b=b: self.say(f"{self.button_name(b)}: {self.cost_words(b, False)}"))
                entries.append((self.entry_label(b, usable), action))
        self.open_menu(f"Build with {self.kind_name(w.unit_type)}", entries)
        self.build_worker = w

    # ---- placing a building

    def short_of(self, bid):
        """"needs 50 more minerals" when the top bar says you can't pay for it now."""
        words = self.cost_words(bid)
        return words.split("can't: ", 1)[1] if "can't: " in words else ""

    def start_placing(self, bid, path):
        short = self.short_of(bid)
        if short:
            self.say(f"{self.kind_name(bid)}: {short}")
            return
        r = self.scanner.refresh_pick()
        kind = bid
        if kind in gd.TOWNHALLS:
            spots = [b.spot for b in self.bases if self.hall_at(b.spot, 6) is None]
            spots.sort(key=lambda s: math.hypot(s.x - (r.pos.x if r else self.home.x), s.y - (r.pos.y if r else self.home.y)))
        elif kind in gd.GAS.values():
            taken = [u.pos for u in self.mine() if u.unit_type in gd.GAS.values()]
            geysers = [u.pos for u in self.units if u.alliance == self.NEUTRAL and u.unit_type
                       and "Geyser" in u.unit_type and all(math.hypot(u.pos.x - t.x, u.pos.y - t.y) > 1 for t in taken)]
            anchor = r.pos if r else self.home
            spots = sorted(geysers, key=lambda g: math.hypot(g.x - anchor.x, g.y - anchor.y))[:12]
        else:
            anchor = self.home
            if r is not None and r.kind in ("unit", "base") and (r.unit is None or self.is_structure(r.unit.unit_type)):
                anchor = r.pos
            if self.race == "Protoss" and kind != "Pylon":
                pylons = [u.pos for u in self.mine() if u.unit_type == "Pylon"]
                if pylons:
                    anchor = min(pylons, key=lambda p: math.hypot(p.x - anchor.x, p.y - anchor.y))
            spots = self.spot_list(anchor, SIDE.get(kind, 3), radius_from=3 if self.race != "Protoss" or kind == "Pylon" else 2)
        if not spots:
            self.say(f"No place found for {self.kind_name(kind)}")
            return
        self.placing = {"keys": path, "kind": kind, "spots": spots, "index": 0,
                        "worker": self.build_worker}
        self.say(f"Placing {self.kind_name(kind)}. {self.spot_words()}. "
                 "Control Down for another spot, Enter builds, Escape stops.")

    def spot_words(self):
        p = self.placing
        spot = p["spots"][p["index"]]
        return f"Spot {p['index'] + 1} of {len(p['spots'])}, {self.place_words(spot, near_base=False)}"

    def spot_list(self, anchor, side, radius_from=3, most=24):
        odd = side % 2 == 1
        stuff = [u.pos for u in self.units if u.alliance == self.NEUTRAL and u.unit_type
                 and ("Mineral" in u.unit_type or "Geyser" in u.unit_type)]
        halls = [u.pos for u in self.mine() if u.unit_type in gd.TOWNHALLS]
        mine = [u for u in self.mine() if self.is_structure(u.unit_type)]
        out, seen = [], set()
        for ring in range(radius_from, 16):
            steps = max(8, ring * 4)
            for k in range(steps):
                a = 2 * math.pi * k / steps
                x = round(anchor.x + ring * math.cos(a)) + (0.5 if odd else 0)
                y = round(anchor.y + ring * math.sin(a)) + (0.5 if odd else 0)
                if (x, y) in seen:
                    continue
                seen.add((x, y))
                s = self._P(x, y)
                if any(math.hypot(s.x - p.x, s.y - p.y) < 6 for p in stuff):
                    continue
                if any(math.hypot(s.x - p.x, s.y - p.y) < 4 + side / 2 for p in halls):
                    continue
                if any(math.hypot(s.x - b.pos.x, s.y - b.pos.y) < side / 2 + 1.6 for b in mine):
                    continue
                if all(math.hypot(s.x - q.x, s.y - q.y) >= side for q in out):
                    out.append(s)
                if len(out) >= most:
                    return out
        return out

    def do_spot_next(self):
        if self.placing:
            p = self.placing
            p["index"] = (p["index"] + 1) % len(p["spots"])
            self.say(self.spot_words())

    def do_spot_prev(self):
        if self.placing:
            p = self.placing
            p["index"] = (p["index"] - 1) % len(p["spots"])
            self.say(self.spot_words())

    def do_place(self):
        """Try the spot; spots the game refuses are skipped, up to six."""
        p = self.placing
        if p is None:
            return
        name = self.kind_name(p["kind"])
        for _ in range(min(6, len(p["spots"]))):
            spot = p["spots"][p["index"]]
            if self.place_once(p, spot):
                self.placing = None
                self.add_planned(p["kind"], spot)      # on the scanner at once
                self.say(f"Building {name}, {self.place_words(spot, near_base=False)}")
                return
            p["index"] = (p["index"] + 1) % len(p["spots"])
        self.say(f"The game refused those spots. {self.spot_words()}")

    def place_once(self, p, spot):
        """Bring the spot on the screen, press the keys (the worker must be selected), click."""
        w = p.get("worker")
        card = self.mem.card() or []
        first = p["keys"][0] if p["keys"] else None
        has_build = any(key_code(self.button(b).get("key")) == first for _, b, _, _ in card)
        if not has_build and w is not None:
            self.select_unit(w)
        screen = self._bring(spot)
        if screen is None:
            return False
        self.press_keys(p["keys"])
        card = self.wait_aiming(0.5)
        if not self.aiming(card):
            log(f"MEMPLAY placing: no aiming after keys, card {card}")
            self.press_keys([VK_ESCAPE])
            return False
        screen = self.screen_point(spot) or screen
        mouse.tap(*screen)
        time.sleep(0.2)
        if self.aiming(self.mem.card()):
            self.press_keys([VK_ESCAPE])        # refused: not there
            time.sleep(0.1)
            return False
        return True
