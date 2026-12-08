"""OFFLINE, real time: select the town hall with the Enter menu, then press its
first button's key and watch the card (and which window is in front)."""
import ctypes
import ctypes.wintypes
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
os.environ["REALTIME"] = "1"
import ptrscan as ps  # noqa: E402
import memplay  # noqa: E402
import keys  # noqa: E402
from minimapcal import window_of, front  # noqa: E402
from menutest import pick  # noqa: E402

memplay.speak = lambda text, interrupt=True: print("   SAY:", text)
user32 = ctypes.windll.user32


def mouse_pos():
    p = ctypes.wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def main():
    game = ps.start_game(mapname="10000 Feet", steps=60)
    try:
        hwnd = None
        for _ in range(40):
            hwnd = window_of(game.process.pid)
            if hwnd:
                break
            time.sleep(0.5)
        front(hwnd)
        m = memplay.MemMatch(game.process.pid, hwnd)
        end = time.monotonic() + 20
        while m.mem.loop() < 50 and time.monotonic() < end:
            time.sleep(0.2)
        m.mem.search(again=True)
        m._update()
        m._update()
        print("game loop at the click:", m.mem.loop())
        pick(m, 2, "Command Center")
        front(hwnd)
        m.do_pick_menu()
        print("front is game:", user32.GetForegroundWindow() == hwnd, hex(user32.GetForegroundWindow()), hex(hwnd))
        from s2clientprotocol import sc2api_pb2 as sc
        r = ctypes.wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(r))
        pt = ctypes.wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        print("client", pt.x, pt.y, r.right, r.bottom)
        cc = next(u for u in game.request(observation=sc.RequestObservation())[0].observation.raw_data.units
                  if u.unit_type == 18)
        print("CC at", cc.pos.x, cc.pos.y, "-> mod's screen point", m.screen_point(m._P(cc.pos.x, cc.pos.y)))
        import mouse
        inp = mouse.INPUT(type=0)
        inp.mi = mouse.MOUSEINPUT(0, 0, 0, 2, 0, 0)
        print("SendInput down returns", user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(mouse.INPUT)),
              "error", ctypes.GetLastError())
        inp.mi = mouse.MOUSEINPUT(0, 0, 0, 4, 0, 0)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(mouse.INPUT))
        time.sleep(0.5)
        for _ in range(3):
            obs, _ = game.request(observation=sc.RequestObservation())
            x, y = mouse_pos()
            under = user32.GetAncestor(user32.WindowFromPoint(ctypes.wintypes.POINT(x, y)), 2)
            buf = ctypes.create_unicode_buffer(200)
            user32.GetWindowTextW(under, buf, 200)
            ex = user32.GetWindowLongW(under, -20)
            print("under the cursor:", repr(buf.value), "is game", under == hwnd, "topmost", bool(ex & 8),
                  "dpi aware", user32.IsProcessDPIAware())
            print("API selected:", [u.unit_type for u in obs.observation.raw_data.units if u.is_selected],
                  "panel", m.mem.selection(), "cursor", mouse_pos(), "camera", m.mem.camera())
            time.sleep(0.4)
        before = m.mem.card()
        print("card", [b for _, b, _, _ in before or []])
        t = time.monotonic()
        keys.press(0x53)    # S
        last = before
        while time.monotonic() - t < 2:
            c = m.mem.card()
            if c != last:
                print(f"{time.monotonic() - t:.2f}s card {[b for _, b, _, _ in c or []]}")
                last = c
            time.sleep(0.02)
        print("front is game:", user32.GetForegroundWindow() == hwnd)
        obs, _ = game.request(observation=sc.RequestObservation())
        print("CC orders after S:", [[o.ability_id for o in u.orders] for u in obs.observation.raw_data.units
                                     if u.unit_type == 18])
        class GTI(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("hwndActive", ctypes.c_void_p),
                        ("hwndFocus", ctypes.c_void_p), ("hwndCapture", ctypes.c_void_p),
                        ("hwndMenuOwner", ctypes.c_void_p), ("hwndMoveSize", ctypes.c_void_p),
                        ("hwndCaret", ctypes.c_void_p), ("rc", ctypes.wintypes.RECT)]
        g = GTI(cbSize=ctypes.sizeof(GTI))
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        user32.GetGUIThreadInfo(tid, ctypes.byref(g))
        print("game thread: active", hex(g.hwndActive or 0), "focus", hex(g.hwndFocus or 0), "game", hex(hwnd))
        scan = user32.MapVirtualKeyW(0x53, 0)
        for how in ("vk", "vk+scan", "scan only"):
            if how == "vk":
                keys._send(vk=0x53)
                time.sleep(0.03)
                keys._send(vk=0x53, flags=keys.KEYEVENTF_KEYUP)
            elif how == "vk+scan":
                keys._send(vk=0x53, scan=scan)
                time.sleep(0.03)
                keys._send(vk=0x53, scan=scan, flags=keys.KEYEVENTF_KEYUP)
            else:
                keys._send(scan=scan, flags=0x0008)
                time.sleep(0.03)
                keys._send(scan=scan, flags=0x0008 | keys.KEYEVENTF_KEYUP)
            time.sleep(0.6)
            obs, _ = game.request(observation=sc.RequestObservation())
            print(f"{how}: CC orders", [[o.ability_id for o in u.orders]
                                        for u in obs.observation.raw_data.units if u.unit_type == 18])
        m.mem.close()
    finally:
        game.close()


if __name__ == "__main__":
    main()
