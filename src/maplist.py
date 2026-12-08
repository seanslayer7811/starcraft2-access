"""Melee maps you can play against the A.I.: the ones Battle.net has downloaded.

Battle.net keeps every map you have played or watched in its cache as an
.s2ma file. A melee map depends only on the standard game mods (Liberty,
Swarm, Void); arcade and co-op maps list others. The list is kept in
data/maps.json and only new cache files are opened again.
"""
import glob
import json
import os
import re

import paths

CACHE = r"C:\ProgramData\Blizzard Entertainment\Battle.net\Cache"
SAVED = paths.data("maps.json")
STANDARD = re.compile(r"^(Liberty|Swarm|Void)(Multi)? \(Mod\)$")


def _read(path):
    """(name, is_melee) of one cached file, or None if it is not a map."""
    import mpyq
    try:
        archive = mpyq.MPQArchive(path, listfile=False)
        strings = archive.read_file("enUS.SC2Data\\LocalizedData\\GameStrings.txt")
        header = archive.read_file("DocumentHeader") or b""
        has_info = archive.read_file("MapInfo") is not None
    except Exception:
        return None
    if not strings or not has_info:
        return None
    m = re.search(r"^DocInfo/Name=(.*)$", strings.decode("utf-8", "replace"), re.M)
    if not m:
        return None
    deps = [d.decode("utf-8", "replace").split("/")[0][5:]
            for d in re.findall(rb"bnet:[^\x00,]+", header)]
    melee = bool(deps) and all(STANDARD.match(d) for d in deps)
    return m.group(1).strip(), melee


def melee_maps():
    """[(name, path)] of the melee maps in the cache, by name."""
    try:
        with open(SAVED, encoding="utf-8") as f:
            known = json.load(f)
    except (OSError, ValueError):
        known = {}
    found = {}
    for path in glob.glob(os.path.join(CACHE, "**", "*.s2ma"), recursive=True):
        key = f"{path}|{os.path.getmtime(path)}"
        if key not in known:
            info = _read(path)
            known[key] = list(info) if info else None
        if known[key]:
            found[path] = known[key]
    try:
        os.makedirs(os.path.dirname(SAVED), exist_ok=True)
        with open(SAVED, "w", encoding="utf-8") as f:
            json.dump(known, f)
    except OSError:
        pass
    maps = {}
    for path, (name, melee) in found.items():
        if melee:
            maps.setdefault(name, path)   # the same map can be cached twice
    return sorted(maps.items(), key=lambda m: m[0].lower())


MAP_DIR = paths.data("maps")


def playable_path(name, cache_path):
    """The game only opens files named .SC2Map: a copy of the cached map,
    named after it, in data\\maps (made once, again when the cache changes)."""
    safe = re.sub(r'[<>:"/\\|?*]', "", name).strip() or "map"
    target = os.path.join(MAP_DIR, safe + ".SC2Map")
    if (not os.path.exists(target)
            or os.path.getmtime(target) < os.path.getmtime(cache_path)
            or os.path.getsize(target) != os.path.getsize(cache_path)):
        import shutil
        os.makedirs(MAP_DIR, exist_ok=True)
        shutil.copyfile(cache_path, target)
    return target


if __name__ == "__main__":
    for name, path in melee_maps():
        print(name, "|", path)
