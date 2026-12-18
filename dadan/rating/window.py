"""选人列表物理坐标。仅查询前台窗口的客户区，不读取屏幕内容。"""

import ctypes
import sys
from ctypes import wintypes
from functools import cache


@cache
def _user32():
    user = ctypes.WinDLL('user32')
    hwnd = wintypes.HWND
    user.GetForegroundWindow.restype = hwnd
    user.IsWindowVisible.argtypes = [hwnd]
    user.IsIconic.argtypes = [hwnd]
    user.GetClassNameW.argtypes = [hwnd, wintypes.LPWSTR, ctypes.c_int]
    user.GetClientRect.argtypes = [hwnd, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [hwnd, ctypes.POINTER(wintypes.POINT)]
    return user


def _client_rect() -> tuple[int, int, int, int] | None:
    if sys.platform != 'win32':
        return None
    api = _user32()
    hwnd = api.GetForegroundWindow()
    if not hwnd or not api.IsWindowVisible(hwnd) or api.IsIconic(hwnd):
        return None
    name = ctypes.create_unicode_buffer(128)
    if not api.GetClassNameW(hwnd, name, len(name)) or name.value != 'RCLIENT':
        return None
    rect, pos = wintypes.RECT(), wintypes.POINT()
    if not api.GetClientRect(hwnd, ctypes.byref(rect)) or not api.ClientToScreen(hwnd, ctypes.byref(pos)):
        return None
    return pos.x, pos.y, rect.right, rect.bottom


def locate(n: int) -> dict | None:
    """返回浮层屏幕物理坐标（Qt 的 per-monitor DPI 环境）。无法定位时收起。"""
    if not 1 <= n <= 5:
        return None
    try:
        rect = _client_rect()
    except (OSError, AttributeError):
        return None
    if not rect:
        return None
    left, top, w, h = rect
    # 沿用 5.1.31 的头像框标定。单人自定义与五人队的整体中心相同。
    step = h * 0.11085
    width, height = 240, 68 + round(step * (n - 1))
    x = round(w * 0.0898 + h * 0.2153)
    y = round(h * 0.4082 - height / 2)
    if step < 56 or x + width > w or y < 0 or y + height > h:
        return None
    return dict(x=left + x, y=top + y, width=width, height=height, step=step)
