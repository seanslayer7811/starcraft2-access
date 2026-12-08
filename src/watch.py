"""Starts StarCraft2 Access when StarCraft II starts.

Runs in the background (no window) and looks every two seconds for the game's
window. When a new game window appears and the menu reader is not running,
it starts the reader (src/menus.py) and the Hide Claude helper. If you turn
the reader off with Ctrl+Shift+Q, it stays off until the game is started
again.

Start: watch.cmd, or install-autostart.cmd once so it starts with Windows.
Only one copy runs. Log: %LOCALAPPDATA%\\StarCraft2 Access\\watch.log
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time

import paths

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
kernel32.OpenMutexW.restype = ctypes.c_void_p
kernel32.CreateMutexW.restype = ctypes.c_void_p

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHONW = os.path.join(ROOT, ".venv", "Scripts", "pythonw.exe")
READER = os.path.join(ROOT, "src", "menus.py")
HIDE_CLAUDE = next((p for p in (os.path.join(os.path.dirname(ROOT), "hide-claude", "hide_claude.py"),
                                os.path.expanduser(r"~\Projects\hide-claude\hide_claude.py"))
                     if os.path.exists(p)), None)
STARTUP_LINK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup",
                            "StarCraft2 Access.lnk")
OLD_STARTUP = os.path.join(os.path.dirname(STARTUP_LINK), "StarCraft2 Access watcher.cmd")
LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ROOT), "StarCraft2 Access")
LOG = os.path.join(LOG_DIR, "watch.log")

SYNCHRONIZE = 0x00100000
EVERY = 2.0


def log(text):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def say(text):
    try:
        from speech import speak
        speak(text)
    except Exception as e:
        log(f"speech: {e}")


def running(mutex_name):
    """True when the program that holds this named mutex is running."""
    handle = kernel32.OpenMutexW(SYNCHRONIZE, False, mutex_name)
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return True
    return False


def start(script):
    if script == READER and paths.FROZEN:
        command = [sys.executable, "reader"]         # the .exe runs the reader itself
    else:
        python = PYTHONW if os.path.exists(PYTHONW) else shutil.which("pythonw")
        if python is None:
            log(f"no Python to start {script}")
            return
        command = [python, script]
    subprocess.Popen(command, cwd=os.path.dirname(command[0]) if paths.FROZEN else ROOT, close_fds=True,
                     creationflags=0x00000008 | 0x00000200)  # detached, own group
    log(f"started {os.path.basename(script)}")


def install_startup():
    """The .exe puts a shortcut to itself in the Startup folder, so it is
    waiting for the game from the moment you sign in to Windows."""
    if not paths.FROZEN:
        return
    try:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
        link = shell.CreateShortcut(STARTUP_LINK)
        if os.path.exists(STARTUP_LINK) and os.path.normcase(link.TargetPath) == os.path.normcase(sys.executable):
            return
        link.TargetPath = sys.executable
        link.Arguments = "--startup"
        link.WorkingDirectory = os.path.dirname(sys.executable)
        link.Description = "StarCraft2 Access: starts when StarCraft II starts"
        link.Save()
        log(f"startup shortcut: {STARTUP_LINK}")
        if os.path.exists(OLD_STARTUP):
            os.remove(OLD_STARTUP)       # the watcher.cmd of the source version
    except Exception as e:
        log(f"startup shortcut failed: {e}")


def main():
    quiet = "--startup" in sys.argv
    main.mutex = kernel32.CreateMutexW(None, False, "Local\\StarCraft2AccessWatch")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS: one copy only
        if not quiet:
            say("StarCraft 2 Access is already on. It starts by itself when StarCraft 2 starts.")
        return
    log("watching for StarCraft II")
    install_startup()
    if not quiet:
        say("StarCraft 2 Access is on. It starts by itself whenever StarCraft 2 starts.")
    handled = None   # the game window the reader was last started for
    while True:
        hwnd = user32.FindWindowW(None, "StarCraft II") or None
        if hwnd and hwnd != handled:
            handled = hwnd
            if HIDE_CLAUDE and not running("Local\\HideClaudeInGames"):
                start(HIDE_CLAUDE)
            if not running("Local\\StarCraft2Access"):
                start(READER)
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
