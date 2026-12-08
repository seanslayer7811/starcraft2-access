"""Which cached map StarCraft II has open, without touching the game.

Windows' Restart Manager (what installers use to say "close this program
first") tells which programs have a file open. Asked about the cached .s2ma
maps, it names the map the game has loaded: the lobby's map, or the one a
match is loading. Nothing is read from the game's memory.
"""
import ctypes
import ctypes.wintypes as wt
import os
import time

rstrtmgr = ctypes.WinDLL("rstrtmgr")
CCH_RM_SESSION_KEY = 32
CCH_RM_MAX_APP_NAME = 255
CCH_RM_MAX_SVC_NAME = 63


class RM_UNIQUE_PROCESS(ctypes.Structure):
    _fields_ = [("dwProcessId", wt.DWORD), ("ProcessStartTime", wt.FILETIME)]


class RM_PROCESS_INFO(ctypes.Structure):
    _fields_ = [("Process", RM_UNIQUE_PROCESS),
                ("strAppName", wt.WCHAR * (CCH_RM_MAX_APP_NAME + 1)),
                ("strServiceShortName", wt.WCHAR * (CCH_RM_MAX_SVC_NAME + 1)),
                ("ApplicationType", ctypes.c_int), ("AppStatus", wt.ULONG),
                ("TSSessionId", wt.DWORD), ("bRestartable", wt.BOOL)]


def _users(paths):
    """Process ids that have any of these files open."""
    session = wt.DWORD()
    key = ctypes.create_unicode_buffer(CCH_RM_SESSION_KEY + 1)
    if rstrtmgr.RmStartSession(ctypes.byref(session), 0, key):
        return set()
    try:
        files = (wt.LPCWSTR * len(paths))(*paths)
        if rstrtmgr.RmRegisterResources(session, len(paths), files, 0, None, 0, None):
            return set()
        needed, count, reasons = wt.UINT(), wt.UINT(0), wt.DWORD()
        rstrtmgr.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), None, ctypes.byref(reasons))
        if not needed.value:
            return set()
        infos = (RM_PROCESS_INFO * needed.value)()
        count = wt.UINT(needed.value)
        if rstrtmgr.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), infos, ctypes.byref(reasons)):
            return set()
        return {infos[i].Process.dwProcessId for i in range(count.value)}
    finally:
        rstrtmgr.RmEndSession(session)


def open_by(pid, paths):
    """The files of `paths` that process `pid` has open (halving the list:
    a few dozen questions for hundreds of files)."""
    paths = list(paths)
    if not paths or pid not in _users(paths):
        return []
    if len(paths) == 1:
        return paths
    half = len(paths) // 2
    return open_by(pid, paths[:half]) + open_by(pid, paths[half:])


def game_map(pid, maps):
    """(name, path) of the melee map (from maplist.melee_maps()) that the
    game process `pid` has open, or None."""
    by_path = {os.path.normcase(p): (n, p) for n, p in maps}
    found = open_by(pid, [p for _, p in maps])
    for path in found:
        return by_path.get(os.path.normcase(path))
    return None


if __name__ == "__main__":
    import glob
    import subprocess
    import maplist
    out = subprocess.run(["tasklist", "/fi", "imagename eq SC2_x64.exe", "/fo", "csv", "/nh"],
                         capture_output=True, text=True).stdout
    pids = [int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"SC2')]
    print("game", pids)
    t = time.monotonic()
    maps = maplist.melee_maps()
    print(len(maps), "melee maps", round(time.monotonic() - t, 2), "s")
    every = glob.glob(os.path.join(maplist.CACHE, "**", "*.s2m?"), recursive=True)
    for pid in pids:
        t = time.monotonic()
        print("open melee map:", game_map(pid, maps), round(time.monotonic() - t, 3), "s")
        t = time.monotonic()
        print("open cache maps/mods:", [os.path.basename(p) for p in open_by(pid, every)],
              round(time.monotonic() - t, 3), "s", len(every), "files")
