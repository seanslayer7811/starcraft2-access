"""StarCraft2 Access.exe: one program for everything.

    StarCraft2 Access.exe            waits in the background for StarCraft II and
                                     starts the menu reader when the game starts
                                     (and puts itself in the Startup folder)
    StarCraft2 Access.exe reader     the menu reader itself
    StarCraft2 Access.exe play       a game against the A.I. (opens a console
                                     window for the questions); also when the
                                     .exe's name has "Play" in it
    ... play --from-menus            the same, for a game lobby's Start Game:
                                     the lobby's settings, no console, and the
                                     menus come back after the match
"""
import ctypes
import os
import sys

# The .exe has no console; play mode makes one for its questions.
FROZEN = getattr(sys, "frozen", False)


def _console(title):
    kernel32 = ctypes.windll.kernel32
    if kernel32.GetConsoleWindow():
        return
    kernel32.AllocConsole()
    kernel32.SetConsoleTitleW(title)
    sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = sys.stdout


def main():
    args = [a.lower() for a in sys.argv[1:]]
    name = os.path.basename(sys.executable if FROZEN else sys.argv[0]).lower()
    if "reader" in args:
        import menus
        menus.main()
    elif "play" in args or "play" in name:
        if FROZEN and "--from-menus" not in args:   # a lobby's Start Game asks nothing
            _console("StarCraft 2 Access - play")
        sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a.lower() != "play"]
        import play
        play.main()
    else:
        import watch
        watch.main()


if __name__ == "__main__":
    main()
