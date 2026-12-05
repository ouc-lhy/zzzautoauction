"""游戏窗口定位与截屏。

云·绝区零会建三个同名同类的窗口（owner 链），只有一个真的在屏幕上。
选择依据：谁的窗口中心点用 WindowFromPoint 取到的根窗口等于自己，谁就是它。
"""
import ctypes
import ctypes.wintypes as wt

import mss
from PIL import Image

user32 = ctypes.WinDLL("user32", use_last_error=True)

TITLE_KEYS = ("绝区零", "ZenlessZoneZero", "Zenless Zone Zero")

_EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.restype = wt.BOOL


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _client_size(hwnd):
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def _window_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _candidates():
    hits = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        t = _title(hwnd)
        if t and any(k.lower() in t.lower() for k in TITLE_KEYS):
            w, h = _client_size(hwnd)
            if w > 800 and h > 400:
                hits.append((hwnd, t, w, h))
        return True

    user32.EnumWindows(_EnumProc(cb), 0)
    return hits


def find_window():
    hits = _candidates()
    if not hits:
        return None
    scored = []
    for hwnd, title, w, h in hits:
        l, t, r, b = _window_rect(hwnd)
        p = wt.POINT((l + r) // 2, (t + b) // 2)
        hh = user32.WindowFromPoint(p)
        root = user32.GetAncestor(hh, 2) if hh else 0
        on_top = (root == hwnd)
        scored.append((on_top, w * h, hwnd, title, w, h))
    scored.sort(key=lambda x: (not x[0], -x[1]))
    on_top, _, hwnd, title, w, h = scored[0]
    return {
        "hwnd": hwnd,
        "title": title,
        "w": w,
        "h": h,
        "on_top": on_top,
        "hwnds": {s[2] for s in scored},
    }


def client_origin(hwnd):
    """客户区左上角在屏幕上的坐标。"""
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    p = POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y


def grab(win, _sct=None):
    """抓客户区，返回 PIL.Image（RGB）。"""
    ox, oy = client_origin(win["hwnd"])
    box = {"left": ox, "top": oy, "width": win["w"], "height": win["h"]}
    sct = _sct or mss.mss()
    shot = sct.grab(box)
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def is_foreground(win):
    fg = user32.GetForegroundWindow()
    return fg in win.get("hwnds", {win["hwnd"]}) or fg == win["hwnd"]


def focus(win):
    """把游戏切到前台。返回是否成功。"""
    hwnd = win["hwnd"]
    if is_foreground(win):
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    for _ in range(30):
        if is_foreground(win):
            return True
        ctypes.windll.kernel32.Sleep(10)
    return is_foreground(win)
