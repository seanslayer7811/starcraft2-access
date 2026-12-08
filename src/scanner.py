"""The scanner: everything on the map in categories, as in DoW Access.

Ctrl+Page Down / Up change the category, Shift+Page Down / Up the
subcategory, Page Down / Up go through its results, nearest to your base
first. Only what the game shows you is listed: your own things, enemies in
sight, and enemy buildings where you last saw them (the game draws those in
the fog too). Bases are numbered from your main outwards (B1 is your main),
like the points in DoW Access, and keep their number all game.

The lists are worked out from the units the last observation gave, so a key
answers at once without asking the game.
"""
import math

import gamedata as gd

CATEGORIES = ["Bases", "Units", "Buildings", "Enemies", "Resources"]   # no Objects: the user doesn't want rocks

# Neutral things that are not resources, by part of their internal name.
WATCHTOWER = ("XelNagaTower",)
ROCKS = ("Destructible", "Debris", "Rock", "UnbuildableBricks", "UnbuildablePlates",
         "UnbuildableRocks", "CollapsibleTerranTower", "CollapsibleRock")
ZONES = {"InhibitorZone": "Inhibitor Zone", "AccelerationZone": "Acceleration Zone"}


def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


class Pt:
    def __init__(self, x, y):
        self.x, self.y = x, y


def compass(pos, ref):
    dx, dy = pos.x - ref.x, pos.y - ref.y
    return gd.COMPASS[int(((math.degrees(math.atan2(dy, dx)) + 22.5) % 360) // 45)]


def is_mineral(name):
    return "MineralField" in name


def is_geyser(name):
    return "Geyser" in name


def object_kind(name):
    """'Watchtowers', 'Rocks', 'Zones' or None (critters, markers...)."""
    if "Dummy" in name or "Indicator" in name:
        return None              # markers drawn with the real thing
    if name.startswith(WATCHTOWER):
        return "Watchtowers"
    if any(part in name for part in ZONES):
        return "Zones"
    if any(part in name for part in ROCKS):
        return "Rocks"
    return None


def object_name(name):
    if name.startswith(WATCHTOWER):
        return "Xel'Naga Tower"
    for part, spoken in ZONES.items():
        if part in name:
            return spoken
    if "Unbuildable" in name:
        return "Unbuildable plates"
    if "Debris" in name:
        return "Debris"
    if "Collapsible" in name:
        return "Collapsible rock tower"
    return "Rocks"


# ---------------------------------------------------------------- bases

class Base:
    def __init__(self, spot, minerals, geysers):
        self.spot = spot                  # where a town hall goes
        self.minerals = minerals          # positions
        self.geysers = geysers
        self.rich = False
        self.number = 0
        self.start = False
        self.blocked = ""           # what stops a town hall there, if anything
        self.candidates = []


def find_bases(resources, placement=None, starts=()):
    """Group minerals and geysers into bases and list where each base's town
    hall could go, best first (`base.candidates`; the game is asked later
    which it takes). `resources` is [(raw_name, pos)]; `placement(x, y)` says
    whether a cell can be built on (the map's placement grid), or None.

    A base is one mineral line (fields less than 6 apart) with the geysers
    nearest to it. Grouping geysers in too joined bases that sit close
    together into one."""
    minerals = [(n, p) for n, p in resources if is_mineral(n)]
    geysers = [p for n, p in resources if is_geyser(n)]
    parent = list(range(len(minerals)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(minerals)):
        for j in range(i + 1, len(minerals)):
            if dist(minerals[i][1], minerals[j][1]) < 6:
                parent[root(i)] = root(j)
    lines = {}
    for i, item in enumerate(minerals):
        lines.setdefault(root(i), []).append(item)
    def at_start(members):
        return any(dist(p, s) < 14 for _, p in members for s in starts)
    # A small line counts at a start position (some arcade-style maps have one field).
    lines = [members for members in lines.values() if len(members) >= 4 or at_start(members)]
    near = {id(m): [] for m in lines}
    for g in geysers:
        best = min(lines, key=lambda m: min(dist(g, p) for _, p in m), default=None)
        if best is not None and min(dist(g, p) for _, p in best) < 12:
            near[id(best)].append(g)
    with_gas = [m for m in lines if near[id(m)] or at_start(m)]
    if with_gas:
        lines = with_gas         # lines without gas are walls of blocker minerals
    bases = []
    for members in lines:
        spots = [p for _, p in members]
        gas = near[id(members)]
        base = Base(None, spots, gas)
        base.candidates = _hall_spots(spots, gas, placement)
        middle = Pt(sum(p.x for p in spots + gas) / len(spots + gas),
                    sum(p.y for p in spots + gas) / len(spots + gas))
        start = [s for s in starts if dist(s, middle) < 14]
        if start:                # a start position is exactly where its hall stands
            base.candidates.insert(0, Pt(start[0].x, start[0].y))
        if not base.candidates:
            continue
        base.spot = base.candidates[0]
        base.rich = any("Rich" in n for n, _ in members)
        bases.append(base)
    return bases


def _hall_spots(minerals, geysers, placement, most=40):
    everything = minerals + geysers
    cx = sum(p.x for p in everything) / len(everything)
    cy = sum(p.y for p in everything) / len(everything)
    scored = []
    for dx in range(-12, 13):
        for dy in range(-12, 13):
            spot = Pt(math.floor(cx) + dx + 0.5, math.floor(cy) + dy + 0.5)
            if any(dist(spot, m) < 5.5 for m in minerals) or any(dist(spot, g) < 6 for g in geysers):
                continue
            if placement is not None and not _footprint_clear(spot, placement):
                continue
            scored.append((sum(dist(spot, p) for p in everything), spot))
    scored.sort(key=lambda s: s[0])
    return [s for _, s in scored[:most]]

def _footprint_clear(spot, placement):
    """A town hall is 5 by 5 around its centre."""
    x0, y0 = int(spot.x - 2.5), int(spot.y - 2.5)
    return all(placement(x, y) for x in range(x0, x0 + 5) for y in range(y0, y0 + 5))


def number_bases(bases, home, starts, order_key=None):
    """B1 is the base at home; the rest by distance (or `order_key`)."""
    key = order_key or (lambda b: dist(b.spot, home))
    bases.sort(key=key)
    for n, base in enumerate(bases, 1):
        base.number = n
        base.start = any(dist(base.spot, s) < 3 for s in starts) or dist(base.spot, home) < 3
    return bases


# ---------------------------------------------------------------- results

class Result:
    """One thing the scanner can land on."""
    def __init__(self, key, pos, words, unit=None, kind="", base=None):
        self.key = key          # stays the same between refreshes (tag, base number)
        self.pos = pos
        self.words = words      # what is said, without place and count
        self.unit = unit
        self.kind = kind        # "unit", "enemy", "base", "resource", "object"
        self.base = base


class Scanner:
    def __init__(self, match):
        self.m = match
        self.category = 0
        self.sub = 0
        self.index = 0
        self.picked = None      # the Result last said

    # ---- building the lists

    def subcategories(self, category):
        """[(name, [Result])] of a category, empty subcategories left out."""
        m = self.m
        name = CATEGORIES[category]
        if name == "Bases":
            return [("All", [self._base(b) for b in m.bases])]
        if name in ("Units", "Buildings"):
            want_structures = name == "Buildings"
            things = [u for u in m.mine(done=False) if m.is_structure(u.unit_type) == want_structures
                      and m.raw_name(u.unit_type) not in gd.QUIET]
            if not want_structures:
                things = [u for u in things if u.build_progress >= 1]
            results = [self._own(u) for u in things]
            subs = [("All", results)]
            if not want_structures:
                idle = [r for r in results if not r.unit.orders
                        and m.raw_name(r.unit.unit_type) != "Larva"]
                subs.append(("Idle", idle))
                workers = [r for r in results if m.raw_name(r.unit.unit_type) in gd.WORKERS]
                subs.append(("Workers", workers))
                subs.append(("Army", [r for r in results
                                      if m.raw_name(r.unit.unit_type) not in gd.NOT_ARMY]))
            subs += self._by_type(results)
            return [(s, r) for s, r in subs if r]
        if name == "Enemies":
            seen = [u for u in m.units if u.alliance == m.ENEMY
                    and m.raw_name(u.unit_type) not in gd.QUIET
                    and (u.display_type == m.VISIBLE or m.is_structure(u.unit_type))]
            results = [self._enemy(u) for u in seen]
            subs = [("All", results),
                    ("Units", [r for r in results if not m.is_structure(r.unit.unit_type)]),
                    ("Buildings", [r for r in results if m.is_structure(r.unit.unit_type)])]
            subs += self._by_type(results)
            return [(s, r) for s, r in subs if r]
        if name == "Resources":
            geysers, minerals = [], []
            for base in m.bases:
                for g in base.geysers:
                    geysers.append(self._geyser(base, g))
                minerals.append(self._minerals(base))
            return [(s, r) for s, r in (("Minerals", minerals), ("Gas", geysers)) if r]
        if name == "Objects":
            groups = {}
            for u in m.units:
                if u.alliance != m.NEUTRAL:
                    continue
                raw = m.raw_name(u.unit_type)
                kind = object_kind(raw)
                if kind:
                    groups.setdefault(kind, []).append(
                        Result(u.tag, u.pos, object_name(raw), unit=u, kind="object"))
            order = ["Watchtowers", "Rocks", "Zones"]
            return [(k, groups[k]) for k in order if k in groups]
        return []

    def _by_type(self, results):
        kinds = {}
        for r in results:
            kinds.setdefault(self.m.name(r.unit.unit_type), []).append(r)
        return sorted(kinds.items(), key=lambda kv: (-len(kv[1]), kv[0]))

    def _own(self, u):
        return Result(u.tag, u.pos, self.m.describe(u), unit=u, kind="unit")

    def _enemy(self, u):
        words = self.m.describe(u)
        if u.display_type != self.m.VISIBLE:
            words += ", last seen"
        return Result(u.tag, u.pos, words, unit=u, kind="enemy")

    def _base(self, base):
        return Result(("base", base.number), base.spot, self.m.base_words(base), kind="base",
                      base=base)

    def _geyser(self, base, pos):
        taken = self.m.building_at(pos, 1.0)
        words = f"Gas at B{base.number}"
        if taken is not None:
            owner = "yours" if taken.alliance == self.m.SELF else "enemy"
            words += f", {owner} {self.m.name(taken.unit_type)}"
            if taken.alliance == self.m.SELF and taken.build_progress < 1:
                words += f" {int(taken.build_progress * 100)} percent"
            elif taken.alliance == self.m.SELF and taken.vespene_contents:
                words += f", {taken.vespene_contents} left"
        else:
            unit = self.m.neutral_at(pos)
            if unit is not None and unit.vespene_contents:
                words += f", free, {unit.vespene_contents} left"
            else:
                words += ", free"
        return Result(("gas", round(pos.x), round(pos.y)), pos, words, kind="resource", base=base)

    def _minerals(self, base):
        left = 0
        for p in base.minerals:
            unit = self.m.neutral_at(p)
            if unit is not None:
                left += unit.mineral_contents
        mid = Pt(sum(p.x for p in base.minerals) / len(base.minerals),
                 sum(p.y for p in base.minerals) / len(base.minerals))
        words = f"Minerals at B{base.number}, {len(base.minerals)} fields"
        if base.rich:
            words += ", rich"
        if left:
            words += f", {left} left"
        return Result(("minerals", base.number), mid, words, kind="resource", base=base)

    def current(self, category=None):
        """(subcategory list, results) of the current place, nearest first."""
        subs = self.subcategories(self.category if category is None else category)
        return subs

    def _sorted(self, results):
        home = self.m.home
        if self.m.bases and results and results[0].kind == "base":
            return sorted(results, key=lambda r: r.base.number)
        # Nearest first, by steps of 8 so that units walking about (workers
        # mining) do not swap places in the list between two key presses.
        return sorted(results, key=lambda r: (int(dist(r.pos, home) // 8), str(r.key)))

    # ---- keys

    def say_result(self, results, sub_name=None, category_name=None):
        if not results:
            return "Nothing"
        self.index = min(self.index, len(results) - 1)
        r = results[self.index]
        self.picked = r
        words = r.words
        place = self.m.place_words(r.pos, near_base=r.kind not in ("base", "resource"))
        text = f"{words}, {place}, {self.index + 1} of {len(results)}"
        if sub_name:
            text = f"{sub_name}: {text}"
        if category_name:
            text = f"{category_name}, {text}"
        return text

    def _state(self):
        subs = self.subcategories(self.category)
        if not subs:
            return subs, None, []
        self.sub = min(self.sub, len(subs) - 1)
        name, results = subs[self.sub]
        return subs, name, self._sorted(results)

    def move_category(self, step):
        for _ in range(len(CATEGORIES)):
            self.category = (self.category + step) % len(CATEGORIES)
            subs = self.subcategories(self.category)
            if subs or CATEGORIES[self.category] == "Enemies":
                break
        self.sub = self.index = 0
        subs, sub_name, results = self._state()
        cat = CATEGORIES[self.category]
        if not results:
            self.picked = None
            return f"{cat}, none in sight" if cat == "Enemies" else f"{cat}, none"
        return self.say_result(results, category_name=cat,
                               sub_name=None if sub_name == "All" else sub_name)

    def move_sub(self, step):
        subs = self.subcategories(self.category)
        if not subs:
            return f"{CATEGORIES[self.category]}, none"
        self.sub = (self.sub + step) % len(subs)
        self.index = 0
        name, results = subs[self.sub]
        return self.say_result(self._sorted(results), sub_name=name)

    def move_item(self, step):
        subs, sub_name, results = self._state()
        if not results:
            return f"{CATEGORIES[self.category]}, none"
        # Stay with the thing picked last even if the list changed under it.
        if self.picked is not None:
            keys = [r.key for r in results]
            if self.picked.key in keys:
                self.index = keys.index(self.picked.key)
            self.index = (self.index + step) % len(results)
        else:
            self.index = 0
        return self.say_result(results)

    def jump(self, last):
        subs, sub_name, results = self._state()
        if not results:
            return f"{CATEGORIES[self.category]}, none"
        self.index = len(results) - 1 if last else 0
        return self.say_result(results)

    def refresh_pick(self):
        """The picked result as it is now (it may have moved or died)."""
        if self.picked is None:
            return None
        if self.picked.unit is not None:
            unit = self.m.unit_by_tag(self.picked.unit.tag)
            if unit is None:
                return self.picked if self.picked.kind == "enemy" else None
            self.picked.unit = unit
            self.picked.pos = unit.pos
        return self.picked
