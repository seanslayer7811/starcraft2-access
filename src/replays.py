"""The replay list, from the replay files on disk (the Replays screen shows
the same files, newest first)."""
import glob
import os
import time

ACCOUNTS = os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II", "Accounts")


def folder():
    """The Multiplayer replay folder of the account used most recently."""
    found = glob.glob(os.path.join(ACCOUNTS, "*", "*", "Replays", "Multiplayer"))
    if not found:
        return None
    return max(found, key=os.path.getmtime)


def newest_first():
    """[(name, saved time)] of the replays, newest first."""
    path = folder()
    if not path:
        return []
    files = glob.glob(os.path.join(path, "*.SC2Replay"))
    files.sort(key=os.path.getmtime, reverse=True)
    return [(os.path.splitext(os.path.basename(f))[0], os.path.getmtime(f)) for f in files]


def say_date(stamp):
    t = time.localtime(stamp)
    return f"{t.tm_mday} {time.strftime('%B %Y', t)}"
