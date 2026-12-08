"""Press keys and type text into the game, the way a real keyboard would (SendInput)."""
import ctypes
import ctypes.wintypes as wt
import time

from keyhook import OWN_KEY

user32 = ctypes.windll.user32

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_BACK, VK_RETURN, VK_END, VK_HOME = 0x08, 0x0D, 0x23, 0x24


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _send(vk=0, scan=0, flags=0):
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(vk, scan, flags, 0, OWN_KEY)   # the reader's hook lets it pass
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def press(vk, times=1, gap=0.01):
    for _ in range(times):
        _send(vk=vk)
        _send(vk=vk, flags=KEYEVENTF_KEYUP)
        time.sleep(gap)


def combo(mods, vk):
    """Hold the modifier keys (e.g. [0x12] for Alt), press vk, let go."""
    for m in mods:
        _send(vk=m)
    _send(vk=vk)
    time.sleep(0.03)
    _send(vk=vk, flags=KEYEVENTF_KEYUP)
    for m in reversed(mods):
        _send(vk=m, flags=KEYEVENTF_KEYUP)


def type_text(text, gap=0.01):
    """Type text as characters (no key layout needed)."""
    for ch in text:
        _send(scan=ord(ch), flags=KEYEVENTF_UNICODE)
        _send(scan=ord(ch), flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)
        time.sleep(gap)
