"""鼠标输入。走 SendInput，带绝对坐标归一化，游戏能收到。"""
import ctypes
import ctypes.wintypes as wt
import time

user32 = ctypes.WinDLL("user32", use_last_error=True)

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000
INPUT_MOUSE = 0
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _send(*inputs):
    n = len(inputs)
    arr = (INPUT * n)(*inputs)
    sent = user32.SendInput(n, arr, ctypes.sizeof(INPUT))
    if sent != n:
        raise OSError("SendInput 失败，error=%d" % ctypes.get_last_error())


def _mi(flags, dx=0, dy=0):
    i = INPUT()
    i.type = INPUT_MOUSE
    i.u.mi = MOUSEINPUT(dx, dy, 0, flags, 0, None)
    return i


def _norm(x, y):
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    ax = int(round((x - vx) * 65535.0 / max(1, vw - 1)))
    ay = int(round((y - vy) * 65535.0 / max(1, vh - 1)))
    return ax, ay


def move_screen(x, y):
    ax, ay = _norm(x, y)
    _send(_mi(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay))


def click_screen(x, y, settle=0.0):
    """移动 + 按下 + 抬起塞进同一次 SendInput。

    分三次调用时，中间任何一帧被别的进程（含云游戏客户端自己的光标回弹）
    挪走光标，按下就会落到错的位置上。一次插入保证顺序和坐标一致。
    """
    ax, ay = _norm(x, y)
    _send(_mi(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay),
          _mi(MOUSEEVENTF_LEFTDOWN),
          _mi(MOUSEEVENTF_LEFTUP))


def click_client(win_origin, xy, settle=0.0):
    """xy 是客户区相对坐标，自动换算成屏幕坐标。"""
    x, y = xy
    click_screen(win_origin[0] + x, win_origin[1] + y, settle)


def cursor_pos():
    class P(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    p = P()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def is_key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)
