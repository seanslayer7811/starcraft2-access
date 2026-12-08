"""Make data/buttons.json: what the command card's buttons are, for the
gameplay menus in the official game.

  buttons: {button id: {"name": "Train SCV", "tip": tooltip text, "key": "S"}}
     from the game's own string and hotkey tables dumped by tools/casc.py
     (the melee GameStrings first, then the others for what they lack; the
     Standard hotkeys, the plain "Button/Hotkey/ID=K" lines).
  costs: {unit or upgrade name: [minerals, gas, supply]} from an OFFLINE
     bot-API game's RequestData (the same numbers the game's tooltips show);
     a morph (Orbital Command) is the difference from what it comes from.

    buildbuttons.py          (starts an offline game for the costs)
    buildbuttons.py nocosts  (keeps the costs already in the file)
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRINGS = os.path.join(ROOT, "data", "casc", "strings")
OUT = os.path.join(ROOT, "data", "buttons.json")
NAME_RE = re.compile(r"(?m)^Button/(Name|Tooltip)/([^=/\r\n]+)=(.*)$")
UNIT_RE = re.compile(r"(?m)^Unit/Name/([^=/\r\n]+)=(.*)$")
KEY_RE = re.compile(r"(?m)^Button/Hotkey/([^=/\r\n]+)=(.*)$")


def clean(text):
    """Game markup to plain words: <n/> line breaks, <c ...>colour</c>, <d ref=.../> numbers."""
    text = text.replace("<n/>", " ").replace("<br/>", " ")
    text = re.sub(r"<d [^>]*/>", "some", text)
    text = re.sub(r"<[^>]*>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def tables():
    files = []
    for f in os.listdir(STRINGS):
        t = open(os.path.join(STRINGS, f), encoding="utf-8", errors="replace").read()
        files.append((f, t))
    core = [t for f, t in files if "Button/Name/SCV=Train SCV" in t]
    core.sort(key=len, reverse=True)          # the newest (largest) melee copy first
    rest = [t for f, t in files if "Button/Name/SCV=Train SCV" not in t]
    names, tips, units = {}, {}, {}
    for t in core + rest:
        for kind, bid, text in NAME_RE.findall(t):
            (names if kind == "Name" else tips).setdefault(bid, text.strip())
        for uid, text in UNIT_RE.findall(t):
            units.setdefault(uid, text.strip())
    keys = {}
    hot = [t for f, t in files if "Button/Hotkey/TerranBuild=" in t]
    for t in hot + [t for f, t in files if t not in hot]:
        for bid, k in KEY_RE.findall(t):
            if re.search(r"_(NRS|USD|USDL|SC1|GRID|LFT|LH)\w*$", bid):
                continue                        # the other hotkey profiles
            keys.setdefault(bid, k.strip())
    return names, tips, units, keys


def costs():
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    sys.path.insert(0, os.path.join(ROOT, "src"))
    import ptrscan as ps
    from s2clientprotocol import sc2api_pb2 as sc
    game = ps.start_game(steps=4)
    try:
        data, _ = game.request(data=sc.RequestData(unit_type_id=True, upgrade_id=True))
    finally:
        game.close()
    by_id = {u.unit_id: u for u in data.units}
    out = {}
    for u in data.units:
        if not u.name or not u.available:
            continue
        m, g = u.mineral_cost, u.vespene_cost
        for alias in u.tech_alias:              # a morph pays the difference
            base = by_id.get(alias)
            if base is not None and base.name not in ("", u.name):
                m, g = m - base.mineral_cost, g - base.vespene_cost
                break
        if u.name in ("Hatchery", "SpawningPool", "Extractor", "EvolutionChamber", "SpineCrawler",
                      "SporeCrawler", "RoachWarren", "BanelingNest", "HydraliskDen", "InfestationPit",
                      "NydusNetwork", "UltraliskCavern"):
            m -= 50                             # the drone's 50 is counted in the data
        out.setdefault(u.name, [max(0, m), max(0, g), round(u.food_required, 1)])
    for up in data.upgrades:
        if up.name:
            out.setdefault(up.name, [up.mineral_cost, up.vespene_cost, 0])
    needs = {"PlanetaryFortress": "EngineeringBay", "OrbitalCommand": "Barracks", "Lair": "SpawningPool",
             "Hive": "InfestationPit", "GreaterSpire": "Hive"}
    for u in data.units:
        req = by_id.get(u.tech_requirement)
        if u.name and u.available and req is not None and req.name:
            needs.setdefault(u.name, req.name)
    return out, needs


# What the game's buttons charge where the data gives the whole unit's price
# (a morph from another unit) or counts it differently.
PRICES = {"Baneling": [25, 25, 0.5], "Ravager": [25, 75, 3.0], "BroodLord": [150, 150, 4.0],
          "LurkerMP": [50, 100, 3.0], "Hive": [200, 150, 0], "GreaterSpire": [100, 150, 0],
          "Spire": [200, 200, 0], "Archon": [0, 0, 4.0]}


def fixed(cost, needs):
    cost.update(PRICES)
    for table in (cost, needs):
        for k in [k for k in table if k.endswith("MP")]:
            table.setdefault(k[:-2], table[k])      # LurkerDenMP -> LurkerDen
    for k, v in list(needs.items()):
        if v.endswith("MP") and v[:-2] in cost:
            needs[k] = v[:-2]
    return cost, needs


def main():
    names, tips, units, keys = tables()
    old = {}
    if os.path.exists(OUT):
        old = json.load(open(OUT, encoding="utf-8"))
    if "nocosts" in sys.argv:
        cost, needs = old.get("costs", {}), old.get("needs", {})
    else:
        cost, needs = costs()
    cost, needs = fixed(cost, needs)
    buttons = {}
    for bid in set(names) | set(keys):
        b = {}
        if bid in names:
            b["name"] = clean(names[bid])
        if bid in tips:
            b["tip"] = clean(tips[bid])
        if bid in keys:
            b["key"] = keys[bid]
        buttons[bid] = b
    out = {"buttons": buttons, "units": {k: clean(v) for k, v in units.items()}, "costs": cost,
           "needs": needs}
    print("needs e.g.", {k: needs.get(k) for k in ("OrbitalCommand", "Marauder", "Factory", "Stalker")})
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    for bid in ("SCV", "TerranBuild", "SupplyDepot", "Move", "MoveHoldPosition", "GatherTerr", "Cancel",
                "OrbitalCommand", "Rally", "Lift", "ProtossBuild", "Pylon", "ZergBuild", "Larva"):
        print(bid, buttons.get(bid))
    print(len(buttons), "buttons;", len(cost), "costs; e.g.", {k: cost.get(k) for k in
                                                               ("SCV", "OrbitalCommand", "Stimpack", "SpawningPool")})


if __name__ == "__main__":
    main()
