"""What the campaign page says, read from the player's own save files.

Each campaign keeps <Name>CampaignSave.SC2Save in the account's Saves folder.
It is an MPQ archive; its save.details part holds the very text the campaign
page shows (last mission, its description, missions completed, difficulty),
so nothing has to be read off the screen.
"""
import glob
import os
import re

# (name on the page, start of the save file's name)
CAMPAIGNS = [
    ("Wings of Liberty", "Liberty"),
    ("Heart of the Swarm", "Swarm"),
    ("Legacy of the Void", "Void"),
    ("Nova Covert Ops", "Nova"),
]

_PIECE = re.compile(rb'<s val="(\w+)">([^<\x00-\x1f]*)')


def _saves_folder():
    root = os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II", "Accounts")
    folders = glob.glob(os.path.join(root, "*", "*", "Saves"))
    return max(folders, key=os.path.getmtime) if folders else None


def _title(text):
    text = text.strip()
    return text.title() if text.isupper() else text


def summary(prefix):
    """The campaign page's text for one campaign as a sentence, or None."""
    folder = _saves_folder()
    if folder is None:
        return None
    path = os.path.join(folder, prefix + "CampaignSave.SC2Save")
    if not os.path.exists(path):
        return "Not started"
    stamp = (path, os.path.getmtime(path))
    if stamp in _cache:
        return _cache[stamp]
    _cache[stamp] = _read(path)
    return _cache[stamp]


_cache = {}


def _read(path):
    try:
        import mpyq
        details = mpyq.MPQArchive(path).read_file("save.details") or b""
    except Exception:
        return None
    pieces = [(k.decode(), v.decode("utf-8", "replace")) for k, v in _PIECE.findall(details)]
    words, title = [], None
    for key, value in pieces:
        if key == "CampaignPanelLastMissionTitle":
            words.append(f"Last mission: {_title(value)}.")
        elif key == "CampaignPanelLastMissionDescription":
            words.append(value.strip())
        elif key == "CampaignPanelItemTitle":
            title = _title(value).rstrip(":")
        elif key == "CampaignPanelItemText" and title:
            words.append(f"{title}: {_title(value)}.")
            title = None
    return " ".join(words) or None


if __name__ == "__main__":
    for name, prefix in CAMPAIGNS:
        print(name, "-", summary(prefix))
