"""Press keys in the game the way you would, for testing, and print what the
mod said since (its SPOKEN log lines).

    press.py down down enter ctrl+next shift+prior "wait 2"

Key names: up down left right enter escape tab home end prior (Page Up)
next (Page Down) space backslash bracketleft bracketright f1-f12, a letter
or digit; with ctrl+, shift+, alt+. "wait N" waits N seconds. The keys carry
no mark, so the mod's own keyboard hook takes them like real ones. Only
presses while the StarCraft II window is in front.
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time

user32 = ctypes.windll.user32
LOGS = os.path.join(os.environ["LOCALAPPDATA"], "StarCraft2 Access")
NAMES = {"up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "enter": 0x0D, "escape": 0x1B,
         "tab": 0x09, "home": 0x24, "end": 0x23, "prior": 0x21, "next": 0x22, "space": 0x20,
         "backslash": 0xDC, "bracketleft": 0xDB, "bracketright": 0xDD, "backspace": 0x08}
NAMES.update({f"f{n}": 0x6F + n for n in range(1, 13)})
MODS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def send(vk, up=False):
    flags = (0x2 if up else 0) | (0x1 if vk in EXTENDED else 0)
    inp = INPUT(type=1)
    inp.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def game_in_front():
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(64)
    user32.GetWindowTextW(hwnd, buf, 64)
    return buf.value == "StarCraft II"


def press(combo):
    parts = combo.lower().split("+")
    mods = [MODS[p] for p in parts[:-1]]
    key = parts[-1]
    vk = NAMES.get(key) or ord(key.upper())
    for m in mods:
        send(m)
    send(vk)
    time.sleep(0.03)
    send(vk, up=True)
    for m in reversed(mods):
        send(m, up=True)


def log_size(name):
    try:
        return os.path.getsize(os.path.join(LOGS, name))
    except OSError:
        return 0


def tail(name, start):
    try:
        with open(os.path.join(LOGS, name), encoding="utf-8", errors="replace") as f:
            f.seek(start)
            return f.read()
    except OSError:
        return ""


def main():
    before = {n: log_size(n) for n in ("sc2-access.log", "play.log")}
    for arg in sys.argv[1:]:
        if arg.startswith("wait"):
            time.sleep(float(arg.split()[1]) if " " in arg else 1.0)
            continue
        if not game_in_front():
            print("STOP: the game is not in front")
            break
        press(arg)
        time.sleep(0.6)
    time.sleep(0.8)
    for name, start in before.items():
        for line in tail(name, start).splitlines():
            if any(w in line for w in ("SPOKEN", "LOBBY", "START", "ERROR", "KEY", "VERSUS", "SAY", "END")):
                print(name[:4], line[:400])


if __name__ == "__main__":
    main()
