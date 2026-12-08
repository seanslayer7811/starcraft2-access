"""Find the StarCraft II window, take a picture of it, and measure small spots.

Nothing here touches the game process or its window: the picture is copied
from the screen (what Windows already shows) while the game is in front.
PrintWindow is not used: it makes the game draw its window again into a copy,
and that showed as black flashes. No text is read from the picture; it is
only used to tell which of a few known buttons is lit up.
"""
import ctypes
import ctypes.wintypes as wt

import numpy as np

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

# Physical pixels everywhere, so measured spots and mouse clicks agree.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

GAME_TITLE = "StarCraft II"


def find_window():
    return user32.FindWindowW(None, GAME_TITLE) or None


def is_foreground(hwnd):
    return hwnd is not None and user32.GetForegroundWindow() == hwnd


def client_rect(hwnd):
    """The window's client area in screen coordinates: (left, top, width, height)."""
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right - r.left, r.bottom - r.top


SRCCOPY = 0x00CC0020   # a plain copy: no CAPTUREBLT, which makes windows flicker


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def _copy_screen(left, top, width, height):
    """The screen's pixels in a rectangle, as BGRA."""
    hdc_screen = user32.GetDC(None)
    hdc = gdi32.CreateCompatibleDC(hdc_screen)
    bmp = gdi32.CreateCompatibleBitmap(hdc_screen, width, height)
    old = gdi32.SelectObject(hdc, bmp)
    try:
        if not gdi32.BitBlt(hdc, 0, 0, width, height, hdc_screen, left, top, SRCCOPY):
            return None
        info = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0,
                                0, 0, 0, 0, 0)
        buf = np.empty((height, width, 4), dtype=np.uint8)
        lines = gdi32.GetDIBits(hdc, bmp, 0, height, buf.ctypes.data_as(ctypes.c_void_p),
                                ctypes.byref(info), 0)
        return buf if lines == height else None
    finally:
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(hdc)
        user32.ReleaseDC(None, hdc_screen)


def _blank(bgra):
    return not bgra[::37, ::37, :3].any()


def capture(hwnd):
    """(rect, BGRA array) of the game window, or None when no good picture was
    had. Only while the game is in front: then the screen shows it."""
    if not is_foreground(hwnd):
        return None
    rect = client_rect(hwnd)
    left, top, width, height = rect
    if width <= 0 or height <= 0:
        return None
    bgra = _copy_screen(left, top, width, height)
    if bgra is None or _blank(bgra):
        return None
    return rect, bgra


def spot(bgra, fx, fy, fw, fh):
    """Mean brightness (0-255) and mean colour (r, g, b) of a box given as
    fractions of the picture: centre fx, fy, size fw, fh."""
    h, w = bgra.shape[:2]
    x0, x1 = int((fx - fw / 2) * w), int((fx + fw / 2) * w)
    y0, y1 = int((fy - fh / 2) * h), int((fy + fh / 2) * h)
    box = bgra[max(0, y0):max(1, y1), max(0, x0):max(1, x1), :3].astype(np.float32)
    if box.size == 0:
        return 0.0, (0.0, 0.0, 0.0)
    b, g, r = box[..., 0].mean(), box[..., 1].mean(), box[..., 2].mean()
    return float(box.max(axis=2).mean()), (float(r), float(g), float(b))
