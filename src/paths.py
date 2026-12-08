"""Where the mod's files are.

RESOURCES: files that come with the mod (the game's strings, the dialog
pictures, NVDA's client). In the .exe they are unpacked with it.
DATA: files the mod writes (your last game choices, the map list, map
copies). Next to the code when run from source; in
%LOCALAPPDATA%\\StarCraft2 Access\\data when run as the .exe.
"""
import os
import sys

FROZEN = getattr(sys, "frozen", False)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESOURCES = getattr(sys, "_MEIPASS", ROOT)
if FROZEN:
    DATA = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "StarCraft2 Access", "data")
else:
    DATA = os.path.join(ROOT, "data")


def resource(*parts):
    return os.path.join(RESOURCES, *parts)


def data(*parts):
    return os.path.join(DATA, *parts)
