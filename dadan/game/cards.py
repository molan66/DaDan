"""Optional foreground SendInput fallback for the legacy 16:9 card layout."""
import ctypes
import os
import time
from ctypes import wintypes as wt
from dataclasses import dataclass

from ..privilege import is_admin

SUPPORTED_QUEUES = frozenset((450, 451, 452, 720, 721, 2400, 3270))
_CARD_CENTER_X = 0.4988
_CARD_STEP_X = 0.1391 + 0.03125
_CARD_X_RATIOS = (_CARD_CENTER_X, _CARD_CENTER_X - _CARD_STEP_X / 2,
                  _CARD_CENTER_X + _CARD_STEP_X / 2,
                  _CARD_CENTER_X - _CARD_STEP_X, _CARD_CENTER_X + _CARD_STEP_X)
_CARD_Y_OFFSETS = (0, 12)
CARD_CANDIDATE_COUNT = len(_CARD_X_RATIOS) * len(_CARD_Y_OFFSETS)

_INPUT_MOUSE = 0
_MOVE = 0x0001
_LEFTDOWN = 0x0002
_LEFTUP = 0x0004
_ABSOLUTE = 0x8000
_VIRTUALDESK = 0x4000
_GA_ROOT = 2
_SM_CXSCREEN = 0
_SM_CYSCREEN = 1
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79


@dataclass(frozen=True)
class CardResult:
    status: str
    message: str
    detail: str = ''

    def __bool__(self):
        return self.status == 'sent'


class _MouseInput(ctypes.Structure):
    _fields_ = [('dx', wt.LONG), ('dy', wt.LONG), ('mouseData', wt.DWORD),
                ('dwFlags', wt.DWORD), ('time', wt.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


class _InputUnion(ctypes.Union):
    _fields_ = [('mi', _MouseInput)]


class _Input(ctypes.Structure):
    _anonymous_ = ('u',)
    _fields_ = [('type', wt.DWORD), ('u', _InputUnion)]


def card_point(width,height):
    # 1280×720 reference. Left card of two and middle card of three overlap
    # between x=550 and x=619. SendInput moves the pointer there for one click.
    if width<1024 or width>2560 or height<576 or abs(width*9-height*16)>16:
        return None
    return round(width*585/1280),round(height*330/720)


def card_points(width, height):
    """Return the five legacy 2/3-card centers at two safe vertical bands."""
    if width < 1024 or width > 2560 or height < 576 or abs(width * 9 - height * 16) > 16:
        return []
    points=[]
    for y_offset in _CARD_Y_OFFSETS:
        for x_ratio in _CARD_X_RATIOS:
            point=(round(width*x_ratio),round(height*.4576)+y_offset)
            if 0 < point[0] < width and 0 < point[1] < height and point not in points:
                points.append(point)
    return points


def foreground_card(folder,allowed,candidate=0):
    if os.name!='nt' or not folder or os.getenv('DADAN_OFFLINE')=='1' or not allowed():
        return CardResult('skip','点卡环境不可用或操作已取消')
    admin=is_admin()
    if admin is not True:
        return CardResult('skip','点卡需要管理员权限，请停止脚本后重新开启自动选英雄')
    import psutil
    from .local import _owned_client
    u=ctypes.WinDLL('user32')
    u.GetForegroundWindow.restype=wt.HWND
    u.GetClassNameW.argtypes=[wt.HWND,wt.LPWSTR,ctypes.c_int]
    u.GetClientRect.argtypes=[wt.HWND,ctypes.POINTER(wt.RECT)]
    u.GetWindowThreadProcessId.argtypes=[wt.HWND,ctypes.POINTER(wt.DWORD)]
    u.ClientToScreen.argtypes=[wt.HWND,ctypes.POINTER(wt.POINT)]
    u.ScreenToClient.argtypes=[wt.HWND,ctypes.POINTER(wt.POINT)]
    u.WindowFromPoint.argtypes=[wt.POINT]
    u.WindowFromPoint.restype=wt.HWND
    u.GetAncestor.argtypes=[wt.HWND,wt.UINT]
    u.GetAncestor.restype=wt.HWND
    u.GetSystemMetrics.argtypes=[ctypes.c_int]
    u.GetSystemMetrics.restype=ctypes.c_int
    u.SendInput.argtypes=[wt.UINT,ctypes.POINTER(_Input),ctypes.c_int]
    u.SendInput.restype=wt.UINT
    u.GetAsyncKeyState.argtypes=[ctypes.c_int]
    u.GetAsyncKeyState.restype=ctypes.c_short
    u.GetCursorPos.argtypes=[ctypes.POINTER(wt.POINT)]
    u.GetCursorPos.restype=wt.BOOL
    hwnd=u.GetForegroundWindow()
    cls=ctypes.create_unicode_buffer(100)
    rect=wt.RECT()
    if not hwnd or not u.GetClassNameW(hwnd,cls,len(cls)) or cls.value!='RCLIENT':
        return CardResult('skip','点卡已跳过：请将英雄联盟客户端置于前台')
    pid=wt.DWORD()
    if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)):
        return CardResult('skip','点卡已跳过：无法确认前台客户端进程')
    try:
        if _owned_client(psutil.Process(pid.value))!=folder:
            return CardResult('skip','点卡已跳过：前台客户端与当前连接不匹配')
    except psutil.Error:
        return CardResult('skip','点卡已跳过：无法确认前台客户端进程')
    if not u.GetClientRect(hwnd,ctypes.byref(rect)):
        return CardResult('skip','点卡已跳过：无法读取客户端窗口尺寸')
    points=card_points(rect.right,rect.bottom)
    if type(candidate) is not int or not 0<=candidate<len(points):
        if points:
            return CardResult('skip','点卡候选位置无效')
        return CardResult('skip','点卡已跳过：当前窗口尺寸不符合支持的 16:9 布局')
    point=points[candidate]
    screen=wt.POINT(*point)
    if not u.ClientToScreen(hwnd,ctypes.byref(screen)):
        return CardResult('skip','点卡已跳过：无法确认卡片位置')
    target=u.WindowFromPoint(screen)
    if not target or u.GetAncestor(target,_GA_ROOT)!=hwnd:
        return CardResult('skip','点卡已跳过：卡片位置被其他窗口遮挡')
    local=wt.POINT(screen.x,screen.y)
    if not u.ScreenToClient(target,ctypes.byref(local)) or min(local.x,local.y)<0:
        return CardResult('skip','点卡已跳过：卡片位置无效')
    if any(u.GetAsyncKeyState(k)<0 for k in (1,2,4,16,17,18)):
        return CardResult('skip','点卡已跳过：正在使用鼠标或按住修饰键')
    if not allowed() or u.GetForegroundWindow()!=hwnd or u.WindowFromPoint(screen)!=target:
        return CardResult('skip','点卡已取消：前台窗口或选人条件已变化')
    vx=u.GetSystemMetrics(_SM_XVIRTUALSCREEN)
    vy=u.GetSystemMetrics(_SM_YVIRTUALSCREEN)
    vw=u.GetSystemMetrics(_SM_CXVIRTUALSCREEN)
    vh=u.GetSystemMetrics(_SM_CYVIRTUALSCREEN)
    flags=_ABSOLUTE|_VIRTUALDESK
    if vw<=1 or vh<=1:
        vx=vy=0
        vw=u.GetSystemMetrics(_SM_CXSCREEN)
        vh=u.GetSystemMetrics(_SM_CYSCREEN)
        flags=_ABSOLUTE
    if vw<=1 or vh<=1 or not allowed():
        return CardResult('skip','点卡已跳过：无法确认屏幕坐标或操作已取消')
    nx=max(0,min(65535,round((screen.x-vx)*65536.0/vw)))
    ny=max(0,min(65535,round((screen.y-vy)*65536.0/vh)))

    def event(button):
        return _Input(type=_INPUT_MOUSE,
                      mi=_MouseInput(dx=nx,dy=ny,mouseData=0,dwFlags=flags|button,
                                     time=0,dwExtraInfo=0))

    detail=f'候选 {candidate+1}/{len(points)}，窗口 {rect.right}×{rect.bottom}，卡片位置 {point[0]},{point[1]}'
    move=(_Input*1)(event(_MOVE))
    moved=int(u.SendInput(1,move,ctypes.sizeof(_Input)))
    if moved!=1:
        return CardResult('skip','系统未接受鼠标移动，请检查管理员权限并手动选择英雄',
                          detail+'，移动输入 0/1')
    time.sleep(.08)
    cursor=wt.POINT()
    fresh=wt.RECT()
    origin=wt.POINT(*point)
    if (not allowed() or u.GetForegroundWindow()!=hwnd or u.WindowFromPoint(screen)!=target
            or not u.GetClientRect(hwnd,ctypes.byref(fresh))
            or (fresh.right,fresh.bottom)!=(rect.right,rect.bottom)
            or not u.ClientToScreen(hwnd,ctypes.byref(origin))
            or (origin.x,origin.y)!=(screen.x,screen.y)
            or any(u.GetAsyncKeyState(k)<0 for k in (1,2,4,16,17,18))):
        return CardResult('skip','鼠标移动后窗口或操作条件已变化，未发送点击',detail)
    if (not u.GetCursorPos(ctypes.byref(cursor))
            or abs(cursor.x-screen.x)>1 or abs(cursor.y-screen.y)>1):
        return CardResult('skip','鼠标未到达卡片位置或已被移动，未发送点击',detail)
    events=(_Input*2)(event(_LEFTDOWN),event(_LEFTUP))
    sent=int(u.SendInput(2,events,ctypes.sizeof(_Input)))
    detail+=f'，点击输入 {sent}/2'
    if sent==2:
        return CardResult('sent','已发送一次前台点卡，等待客户端确认',detail)
    # If a partial batch reached Windows, always release a possibly held button.
    if sent>=1:
        release=(_Input*1)(event(_LEFTUP))
        u.SendInput(1,release,ctypes.sizeof(_Input))
    return CardResult('unknown' if sent else 'skip',
                      '鼠标输入未完整发送，请手动选择英雄' if sent else
                      '系统未接受点卡输入，请检查管理员权限并手动选择英雄',detail)
