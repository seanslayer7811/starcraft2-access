"""Move the mouse and click, the way a real mouse would (SendInput)."""
import ctypes
import ctypes.wintypes as wt
import time

user32 = ctypes.windll.user32

INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("_pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def move(x, y):
    user32.SetCursorPos(int(x), int(y))


def _button(flags):
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi = MOUSEINPUT(0, 0, 0, flags, 0, 0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def drag(x0, y0, x1, y1, steps=8):
    """Press at (x0, y0), slide to (x1, y1), let go: moves a slider's knob."""
    move(x0, y0)
    time.sleep(0.15)
    _button(MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.05)
    for n in range(1, steps + 1):
        move(x0 + (x1 - x0) * n / steps, y0 + (y1 - y0) * n / steps)
        time.sleep(0.015)
    time.sleep(0.05)
    _button(MOUSEEVENTF_LEFTUP)


MOUSEEVENTF_WHEEL = 0x0800


def wheel(x, y, notches):
    """Turn the wheel over (x, y): positive notches scroll up, negative down,
    one notch at a time (some lists move only one step per message)."""
    move(x, y)
    time.sleep(0.1)
    step = 120 if notches > 0 else -120
    for _ in range(abs(notches)):
        inp = INPUT(type=INPUT_MOUSE)
        inp.mi = MOUSEINPUT(0, 0, ctypes.c_ulong(step).value & 0xFFFFFFFF, MOUSEEVENTF_WHEEL, 0, 0)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        time.sleep(0.02)


MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010


def tap(x, y, right=False):
    """A quick click in a match: no resting first (keys held, like Shift, still count)."""
    move(x, y)
    time.sleep(0.03)
    down, up = ((MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP) if right
                else (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP))
    _button(down)
    time.sleep(0.03)
    _button(up)


def click(x, y):
    # Some of the game's buttons (Cancel in Options, the bottom-right icons)
    # ignore a click unless the pointer has rested on them for a moment first.
    move(x - 4, y)
    time.sleep(0.12)
    move(x, y)
    time.sleep(0.15)
    _button(MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.04)
    _button(MOUSEEVENTF_LEFTUP)
