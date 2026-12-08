"""Low-level keyboard hook for a separate process.

The callback decides per key whether to swallow it (return True) or let it go
on to the game. It runs on the hook thread and must return quickly, so real
work belongs on another thread.
"""
import ctypes
import ctypes.wintypes as wt
import threading

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_QUIT = 0x0012
LLKHF_INJECTED = 0x10
OWN_KEY = 0x53433241   # dwExtraInfo of keys StarCraft2 Access types itself (keys.py)

VK_SHIFT, VK_CONTROL, VK_MENU = 0x10, 0x11, 0x12

LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.GetAsyncKeyState.restype = ctypes.c_short
kernel32.GetModuleHandleW.restype = wt.HMODULE


def is_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def modifiers():
    return is_down(VK_CONTROL), is_down(VK_SHIFT), is_down(VK_MENU)


class KeyHook:
    def __init__(self, on_key_down):
        """on_key_down(vk, ctrl, shift, alt) -> True to swallow the key."""
        self._on_key_down = on_key_down
        self._proc = HOOKPROC(self._callback)  # keep a reference
        self._thread = None
        self._thread_id = None
        self._swallowed = set()

    def _callback(self, code, wparam, lparam):
        if code >= 0:
            info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = info.vkCode
            # Injected keys are handled too: screen readers and test tools send them.
            # Keys the reader types itself go straight to the game.
            if info.dwExtraInfo == OWN_KEY:
                pass
            elif wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                ctrl, shift, alt = modifiers()
                try:
                    swallow = self._on_key_down(vk, ctrl, shift, alt)
                except Exception:
                    swallow = False
                if swallow:
                    self._swallowed.add(vk)
                    return 1
            elif vk in self._swallowed:
                # Swallow the matching key-up too.
                self._swallowed.discard(vk)
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _run(self):
        self._thread_id = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc,
                                        kernel32.GetModuleHandleW(None), 0)
        if not hook:
            raise ctypes.WinError()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(hook)

    def start(self):
        self._thread = threading.Thread(target=self._run, name="keyhook", daemon=True)
        self._thread.start()

    def stop(self):
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
