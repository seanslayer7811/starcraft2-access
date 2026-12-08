"""List the maps in the Battle.net cache with their names and player counts.

Usage: python tools/maps.py [--copy]
  --copy  copies melee maps (2 to 8 players, no custom triggers library) into
          the game's Maps\\StarCraft2Access folder under their real names.
"""
import os
import re
import shutil
import sys
import glob

import mpyq

CACHE = r"C:\ProgramData\Blizzard Entertainment\Battle.net\Cache"
GAME_MAPS = r"C:\Program Files (x86)\StarCraft II\Maps\StarCraft2Access"


def map_info(path):
    try:
        archive = mpyq.MPQArchive(path, listfile=False)
    except Exception as e:
        return None
    files = {}
    for name in ("enUS.SC2Data\\LocalizedData\\GameStrings.txt",
                 "MapInfo", "DocumentHeader"):
        try:
            data = archive.read_file(name)
        except Exception:
            data = None
        files[name] = data
    strings = files["enUS.SC2Data\\LocalizedData\\GameStrings.txt"]
    name = None
    if strings:
        text = strings.decode("utf-8", "replace")
        m = re.search(r"^DocInfo/Name=(.*)$", text, re.M)
        if m:
            name = m.group(1).strip()
    header = files["DocumentHeader"] or b""
    # Melee maps depend only on the standard mods; arcade maps usually list more.
    deps = re.findall(rb"bnet:[^\x00]+|file:[^\x00]+", header)
    return {
        "name": name,
        "has_mapinfo": files["MapInfo"] is not None,
        "deps": [d.decode("utf-8", "replace") for d in deps],
    }


def main():
    copy = "--copy" in sys.argv
    found = []
    for path in glob.glob(os.path.join(CACHE, "**", "*.s2ma"), recursive=True):
        info = map_info(path)
        if not info or not info["name"]:
            continue
        found.append((info["name"], path, info))
    found.sort(key=lambda f: f[0].lower())
    for name, path, info in found:
        print(f"{name}\t{os.path.getsize(path)}\t{path}")
        for d in info["deps"]:
            print(f"    dep {d}")
    if copy:
        os.makedirs(GAME_MAPS, exist_ok=True)
        for name, path, info in found:
            safe = re.sub(r'[<>:"/\\|?*]', "", name).strip()
            dest = os.path.join(GAME_MAPS, safe + ".SC2Map")
            shutil.copyfile(path, dest)
            print("copied", dest)


if __name__ == "__main__":
    main()
