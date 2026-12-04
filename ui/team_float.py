# -*- coding: utf-8 -*-
"""TeamFloatWindow —— 独立「牛马数据」浮层（v5.3）

与旧版内嵌 TeamPowerPanel 的关键区别：
  1. 不再塞进小窗、不再把小窗从 420 拉高到 512；
  2. 独立置顶穿透窗口，跟随 LOL 客户端移动，只在选人阶段出现；
  3. 通过 GDI 抓取客户端窗口帧、识别左侧玩家英雄头像（约 60×60 的彩色块）
     自动定位，不依赖写死的坐标比例 —— 换分辨率 / 客户端界面缩放 / 5 人 / 1 人
     都能对齐。

⚠️ 打包约束：build.spec 显式 exclude 了 PIL / numpy —— 本模块**纯 ctypes +
   PyQt5**，锚点检测不用任何图像库（抓帧走 GDI BitBlt，掩码/连通域走纯 Python，
   1280×720 实测 ~350ms，跑在后台线程）。
"""

import ctypes
import threading
from ctypes import wintypes

from PyQt5.QtCore import Qt, QTimer, QPoint, QRectF, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QGuiApplication, QPainter, QPainterPath
from PyQt5.QtWidgets import QLabel, QWidget

# ==================== 跟随与检测参数 ====================
FOLLOW_MS = 250           # 客户端位置轮询间隔
# v5.3.4: 2s → 1s。选人阶段头像卡是异步渲染的，刚进选人时抓帧常得 0 锚点
# （实测 4 局里 3 局首发 0、1s 后自愈到 1）。缩短重检测间隔，降低"有时不出"。
REDETECT_TICKS = 4        # 250ms × 4 = 1s 重跑一次锚点检测
DETECT_X_RATIO = 0.45     # 只在客户端左侧 45% 内找英雄头像
ICON_MIN_W = 40           # 英雄头像块最小宽（物理像素）
ICON_MAX_W = 95           # 英雄头像块最大宽（排除大立绘）
ICON_MIN_H = 40           # 头像块最小高
ICON_MAX_H = 95           # 头像块最大高
ICON_AREA_MIN = 300       # 连通域最小彩色像素数（排除小文字块）
ICON_ASPECT_MIN = 0.65    # 宽高比下限（接近方形）
ICON_ASPECT_MAX = 1.55
# B 图实测（1280×720 自定义单人）：玩家英雄头像块 y=265-326 x=56-115（60×62 PASS）；
# 召唤师技能块 24×24 因面积 <300 被排除；左侧黄条 8×78 因宽 <40 被排除。
# 5 人图（A）5 个头像 60×60 全 PASS。参数由此钉死。
ICON_COL_TOL = 30         # x 中心聚类容差（同一列的多个头像）
ROW_BAND_GAP = 12         # 行带之间至少间隔多少 px 才算两行

# ==================== v5.4: 玩家列表固定比例（主力定位） ====================
# 为什么不再靠抓帧检测定位：
#   玩家列表在客户端窗口里的位置是**恒定**的（UI 按窗口等比缩放），
#   持续「检测」一个不变的东西，只会凭空引入误差源 —— 实测已经踩到：
#     · 暗色英雄头像饱和度不足 → 漏检 → 浮层整体偏一行
#     · 选人头像异步加载（1→2→3→4→5）→ 每帧重算 → 浮层跳动
#     · 高亮/选中动画改色 → 误判
#   改为直接按比例算，开销 0、永不抖动。抓帧检测降级为「一次性校准」。
#
# 标定来源（三张真实对局截图，1280×720，测「头像框中心」而非文字中心）：
#   图 c49f(5人): 134.5 / 215.5 / 295.0 / 372.5 / 454.0  中心=294.25 步进=79.88
#   图 60fd(5人): 133.5 / 212.5 / 295.5 / 378.0 / 452.5  中心=293.00 步进=79.75
#   图 ff4d(单人): 294.5                                  中心=294.50
# ⚠️ 早期版本误用「名字文字行」标定(125.3/446.2)，算出中心 0.3969H，
#    比头像真实中心高 8px → 浮层整体偏上。现已改用头像框中心重标。
# 关键洞察：玩家列表**垂直居中** —— 三图中心一致在 293.6 ≈ 0.4082H，
# 单人自定义只有自己一行时正落在该中心（用户确认「就是中间位置」）。
# 所以 n 行的第 1 行 = 中心 − (n−1)×step/2，n=1 时正好落在中心。
LIST_CENTER_RATIO = 0.4082   # 列表整体垂直中心 / 客户区高（= 293.9 @720p）
ROW_STEP_RATIO = 0.11085     # 行间距 / 客户区高（= 79.8px @720p）
ICON_RIGHT_RATIO = 0.0898    # 头像右边缘 x / 客户区宽（720p ≈ 115px）
# 浮层左缘 = 头像右缘 + 间隙；间隙按客户区高比例（720p ≈ 155px → 115+155=270）
PANEL_GAP_RATIO = 0.2153
# 校准容差：抓帧检测算出的位置与比例值偏差超过此值才告警（像素）
CALIB_TOL_PX = 6.0
PANEL_ROW_H = 56          # 每行浮层高度（两行文本）
# v5.3.7: 176 → 240。海斗模式第二行加了「海斗胜率/海斗战力」8 字标签后，
# 176px 放不下「海斗胜率50% · KDA3.37 · 海斗战力2219」，被裁到「海斗战」。
# 240px 给 11px 字体的整行留约 16px 余量（实测 224 也贴边，240 更稳）。
PANEL_W = 240             # 浮层宽度
PANEL_PAD_Y = 6           # 上下留白
PANEL_BG = (15, 20, 26, 150)      # 半透明深色底
PANEL_BORDER = (8, 127, 115, 90)  # 品牌色描边

# Win32 扩展样式（只加穿透 / 免激活 / 工具窗，不动 Qt 自己管理的 WS_EX_LAYERED）
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080


# ==================== 抓帧（纯 ctypes GDI，不用 PIL） ====================
# build.spec 显式 exclude 了 PIL/numpy —— 浮层不能 import 它们，否则打包后
# 运行时 ImportError。抓帧走 GDI BitBlt，掩码与连通域走纯 Python
# （实测 1280x720 左侧 45% crop ≈ 350ms，后台线程里跑，不影响 UI）。

class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', ctypes.c_uint32), ('biWidth', ctypes.c_int32),
                ('biHeight', ctypes.c_int32), ('biPlanes', ctypes.c_uint16),
                ('biBitCount', ctypes.c_uint16), ('biCompression', ctypes.c_uint32),
                ('biSizeImage', ctypes.c_uint32), ('biXPelsPerMeter', ctypes.c_int32),
                ('biYPelsPerMeter', ctypes.c_int32), ('biClrUsed', ctypes.c_uint32),
                ('biClrImportant', ctypes.c_uint32)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER)]


_user32 = ctypes.WinDLL('user32', use_last_error=True)
_gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
_user32.GetDC.argtypes = [wintypes.HWND]
_user32.GetDC.restype = wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user32.ReleaseDC.restype = ctypes.c_int
_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
_gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                          ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int,
                          ctypes.c_uint]
_gdi32.BitBlt.restype = wintypes.BOOL
_gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, ctypes.c_uint,
                             ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p,
                             ctypes.c_uint]
_gdi32.GetDIBits.restype = ctypes.c_int
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_gdi32.DeleteDC.restype = wintypes.BOOL
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteObject.restype = wintypes.BOOL

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0


def grab_client_bgra(left, top, right, bottom):
    """GDI 抓取屏幕矩形 (left, top, right, bottom) 的 BGRX 像素。

    返回 (w, h, bytes)。注意 CEF 客户端 PrintWindow 返回黑屏（实测），
    必须走 BitBlt 屏幕拷贝 —— 客户端窗口必须可见（最小化时抓到桌面，
    由调用方用 IsIconic/IsWindowVisible 过滤）。
    """
    w = right - left
    h = bottom - top
    if w <= 0 or h <= 0:
        return 0, 0, b''
    hdc_screen = _user32.GetDC(None)
    if not hdc_screen:
        return 0, 0, b''
    try:
        hdc_mem = _gdi32.CreateCompatibleDC(hdc_screen)
        if not hdc_mem:
            return 0, 0, b''
        try:
            hbm = _gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
            if not hbm:
                return 0, 0, b''
            try:
                old = _gdi32.SelectObject(hdc_mem, hbm)
                _gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, left, top, SRCCOPY)
                bi = BITMAPINFO()
                bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bi.bmiHeader.biWidth = w
                bi.bmiHeader.biHeight = -h        # top-down
                bi.bmiHeader.biPlanes = 1
                bi.bmiHeader.biBitCount = 32
                bi.bmiHeader.biCompression = 0
                buf = ctypes.create_string_buffer(w * h * 4)
                _gdi32.GetDIBits(hdc_mem, hbm, 0, h, buf, ctypes.byref(bi),
                                 DIB_RGB_COLORS)
                _gdi32.SelectObject(hdc_mem, old)
                return w, h, buf.raw
            finally:
                _gdi32.DeleteObject(hbm)
        finally:
            _gdi32.DeleteDC(hdc_mem)
    finally:
        _user32.ReleaseDC(None, hdc_screen)


def _sat_mask_from_bgra(bgra, w, h, crop_w):
    """BGRX 像素的前 crop_w 列 → 「高饱和且足够亮」掩码 bytearray（255/0）。

    英雄头像 / 召唤师头像都是高饱和彩色块，而客户端文字、面板底是低饱和灰白。
    """
    n = h * crop_w
    mask = bytearray(n)
    stride = w * 4
    pos = 0
    for y in range(h):
        base = y * stride
        for x in range(crop_w):
            o = base + x * 4
            b = bgra[o]; g = bgra[o + 1]; r = bgra[o + 2]
            mx = r if r >= g else g
            if b > mx:
                mx = b
            mn = r if r <= g else g
            if b < mn:
                mn = b
            if (mx - mn) > 55 and mx > 60:
                mask[pos] = 255
            pos += 1
    return mask


def detect_rows_bgra(bgra, w, h):
    """在客户端帧（BGRX 字节）上检测英雄头像行。

    思路：英雄头像是左侧玩家卡里「接近方形」的高饱和彩色块（约 60×60），
    而顶栏/底栏是细长条、中心立绘是几百像素的大块、名字文本是 <40px 的小块，
    三者都过不了「方形尺寸」过滤。把同一 x 列的方形块聚成一列，取**头像数最多**
    的一列作为玩家列表（选人界面玩家列恒有最多头像）。

    返回 list[dict]，每项:
        {'cy': 行中心 y（整帧坐标）, 'top': 行带顶, 'bottom': 行带底,
         'icon_right': 该行头像块的最右 x}
    按 cy 升序。检测不到返回 []。
    """
    try:
        from collections import deque

        if w <= 0 or h <= 0:
            return []
        crop_w = max(1, int(w * DETECT_X_RATIO))
        buf = _sat_mask_from_bgra(bgra, w, h, crop_w)

        # 8 邻域连通域标记
        seen = bytearray(crop_w * h)
        comps = []
        for y in range(h):
            base = y * crop_w
            for x in range(crop_w):
                idx = base + x
                if not buf[idx] or seen[idx]:
                    continue
                seen[idx] = 1
                q = deque([(y, x)])
                ys = [y]
                xs = [x]
                n = 1
                while q:
                    cy, cx = q.popleft()
                    for dy in (-1, 0, 1):
                        ny = cy + dy
                        if ny < 0 or ny >= h:
                            continue
                        nbase = ny * crop_w
                        for dx in (-1, 0, 1):
                            nx = cx + dx
                            if nx < 0 or nx >= crop_w:
                                continue
                            j = nbase + nx
                            if buf[j] and not seen[j]:
                                seen[j] = 1
                                q.append((ny, nx))
                                ys.append(ny)
                                xs.append(nx)
                                n += 1
                if n >= ICON_AREA_MIN:
                    comps.append((min(ys), max(ys), min(xs), max(xs), n))

        # 方形过滤：只留「头像大小」的块，排除立绘（大）、文字/标签（小或细长）
        squares = []
        for (y0, y1, x0, x1, n) in comps:
            cw = x1 - x0 + 1
            ch = y1 - y0 + 1
            cy = (y0 + y1) / 2.0
            if not (ICON_MIN_W <= cw <= ICON_MAX_W and ICON_MIN_H <= ch <= ICON_MAX_H):
                continue
            if not (ICON_ASPECT_MIN <= cw / ch <= ICON_ASPECT_MAX):
                continue
            # 排除顶栏/底栏装饰（玩家列表总在画面中段）
            if not (h * 0.12 <= cy <= h * 0.92):
                continue
            squares.append({'cy': cy, 'x0': x0, 'x1': x1, 'y0': y0, 'y1': y1})

        if not squares:
            return []

        # 按 x 中心聚类成「列」
        cols = []
        for s in squares:
            cx = (s['x0'] + s['x1']) / 2.0
            placed = False
            for col in cols:
                if abs(col['cx'] - cx) < ICON_COL_TOL:
                    col['items'].append(s)
                    xs = [it['x0'] + it['x1'] for it in col['items']]
                    col['cx'] = sum(xs) / (2.0 * len(xs))
                    placed = True
                    break
            if not placed:
                cols.append({'cx': cx, 'items': [s]})

        # 玩家列表 = 列中方形块最多的一列（选人界面玩家列恒有最多头像）。
        cols.sort(key=lambda c: (-len(c['items']), c['cx']))
        col = cols[0]
        rows = []
        for s in sorted(col['items'], key=lambda it: it['cy']):
            rows.append({
                'cy': int(round(s['cy'])),
                'top': s['y0'],
                'bottom': s['y1'],
                'icon_right': s['x1'],
            })

        # 去抖：相邻行中心距过近合并（同一头像被切碎成两个连通域时）
        merged = []
        for r in rows:
            if merged and abs(r['cy'] - merged[-1]['cy']) < ROW_BAND_GAP:
                old = merged[-1]
                old['top'] = min(old['top'], r['top'])
                old['bottom'] = max(old['bottom'], r['bottom'])
                old['cy'] = (old['top'] + old['bottom']) // 2
                old['icon_right'] = max(old['icon_right'], r['icon_right'])
            else:
                merged.append(dict(r))
        return merged
    except Exception as e:
        print(f'[TeamFloat] 锚点检测失败: {type(e).__name__}: {e}')
        return []


class TeamFloatWindow(QWidget):
    """独立浮层：置顶 + 鼠标穿透 + 跟随客户端 + 只在选人阶段显示。"""

    # 后台线程抓帧+检测完成 → 主线程（object = dict: {'key', 'rows'}）
    _anchor_sig = pyqtSignal(object)
    # v5.3.1: 跨线程安全入口 —— 外部（含 WS 线程）只能 emit，真正操作控件
    # 由 Qt 按 receiver 亲和排到主线程执行。绝不允许非主线程直接调 hide/setText。
    _sig_set_rows = pyqtSignal(object)
    _sig_clear = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._rows_data = []
        self._anchor_rect = None     # (left, top, right, bottom) 物理
        self._last_client_key = None
        self._last_size = None       # 上次校准时的客户区尺寸
        self._detect_inflight = False
        self._detect_gen = 0
        self._row_labels = []

        self.setWindowTitle('牛马数据')
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedWidth(PANEL_W)

        self._make_labels()

        self._anchor_sig.connect(self._on_anchor_done)
        self._sig_set_rows.connect(self._do_set_rows)
        self._sig_clear.connect(self._do_clear_rows)

        self._timer = QTimer(self)
        self._timer.setInterval(FOLLOW_MS)
        self._timer.timeout.connect(self._tick)

    # ---------- 构建 ----------
    def _make_labels(self):
        for _ in range(5):
            lbl = QLabel(self)     # ⚠️ 必须以 self 为父，否则 grab 时不渲染
            lbl.setWordWrap(False)
            lbl.setTextFormat(Qt.RichText)
            lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            lbl.setStyleSheet('background:transparent;')
            lbl.setVisible(False)
            self._row_labels.append(lbl)
            # 不加入布局：由 _place_and_paint 手工 setGeometry 对齐头像中心

    def _apply_ex_style(self):
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            if ctypes.sizeof(ctypes.c_void_p) == 8:
                get_style = user32.GetWindowLongPtrW
                set_style = user32.SetWindowLongPtrW
            else:
                get_style = user32.GetWindowLongW
                set_style = user32.SetWindowLongW
            set_style.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong)
            set_style.restype = ctypes.c_longlong
            get_style.argtypes = (ctypes.c_void_p, ctypes.c_int)
            get_style.restype = ctypes.c_longlong
            style = get_style(hwnd, GWL_EXSTYLE)
            set_style(hwnd, GWL_EXSTYLE,
                      style | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception as e:
            print(f'[TeamFloat] 应用穿透样式失败: {type(e).__name__}: {e}')

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_ex_style()

    # ---------- 数据入口（跨线程安全：只 emit，主线程槽里真正操作控件） ----------
    def set_rows(self, rows):
        """任意线程调用：把数据排到主线程渲染。"""
        self._sig_set_rows.emit(list(rows or []))

    @pyqtSlot(object)
    def _do_set_rows(self, rows):
        """主线程槽：更新数据 → 立即按比例定位一次（不等 250ms 轮询）。"""
        self._rows_data = list(rows or [])
        if not self._rows_data:
            self._do_clear_rows()
            return
        try:
            from lcu.clicker import find_client_windows
            rects = find_client_windows()
        except Exception:
            rects = []
        if rects:
            r = rects[0]
            if r.get('w', 0) > 300 and r.get('h', 0) > 200:
                key = (r['left'], r['top'], r['right'], r['bottom'])
                self._last_client_key = key
                self._anchor_rect = key
                self._place_and_paint()
                # 进新一局 → 校准一次（只告警，不改位置）
                size = (r['w'], r['h'])
                if size != self._last_size:
                    self._last_size = size
                    self._detect_async(key)
        if not self._timer.isActive():
            self._timer.start()

    def clear_rows(self):
        """任意线程调用：把清空排到主线程。"""
        self._sig_clear.emit()

    @pyqtSlot()
    def _do_clear_rows(self):
        """主线程槽：清数据、停轮询、隐藏。"""
        self._rows_data = []
        self._detect_gen += 1        # 使在途检测结果过期
        self._timer.stop()
        self.hide()

    # ---------- 跟随循环 ----------
    def _tick(self):
        """v5.4: 只做「取客户端窗口 rect → 按比例算位置 → move」。

        不再每帧抓图检测 —— 玩家列表位置恒定，抓帧检测是误差来源而非保障。
        开销：一次 GetWindowRect + 一次 move ≈ 0。
        抓帧只在「首次显示」与「分辨率变化」时跑一次做校准。
        """
        if not self._rows_data:
            return
        try:
            from lcu.clicker import find_client_windows
            rects = find_client_windows()
        except Exception:
            rects = []
        if not rects:
            self.hide()
            return
        r = rects[0]
        w, h = r.get('w', 0), r.get('h', 0)
        if w <= 300 or h <= 200:
            self.hide()
            return
        key = (r['left'], r['top'], r['right'], r['bottom'])
        changed = key != self._last_client_key
        if changed:
            self._last_client_key = key
            self._anchor_rect = key
        self._place_and_paint()
        # 分辨率变了（不是位置变了）才重新校准一次
        if changed and (w, h) != self._last_size:
            self._last_size = (w, h)
            self._detect_async(key)

    def _detect_async(self, key):
        """后台线程抓帧 + 检测，结果经信号排回主线程（检测 ~350ms，不能卡 UI）。"""
        if self._detect_inflight:
            return
        self._detect_inflight = True
        self._detect_gen += 1
        gen = self._detect_gen
        threading.Thread(
            target=self._detect_worker, args=(key, gen),
            daemon=True, name='team-float-detect').start()

    def _detect_worker(self, key, gen):
        rows = []
        try:
            left, top, right, bottom = key
            w, h, bgra = grab_client_bgra(left, top, right, bottom)
            if w > 0:
                rows = detect_rows_bgra(bgra, w, h)
            # v5.3.3: 定位结果落日志 —— 「有时不出战力」需要区分是
            # 抓帧失败 / 检测不到锚点 / 渲染路径问题。
            print('[TeamFloat] 检测: %dx%d 锚点数=%d' % (w, h, len(rows)))
            if rows:
                print('[TeamFloat] 首行 cy=%d icon_right=%d' %
                      (rows[0]['cy'], rows[0]['icon_right']))
        except Exception as e:
            print(f'[TeamFloat] 抓帧/定位失败: {type(e).__name__}: {e}')
        finally:
            self._detect_inflight = False
        try:
            self._anchor_sig.emit({'key': key, 'rows': rows, 'gen': gen})
        except Exception as e:
            print(f'[TeamFloat] 锚点结果派发失败: {type(e).__name__}: {e}')

    @pyqtSlot(object)
    def _on_anchor_done(self, payload):
        """主线程槽：**仅用于一次性校准**，不参与日常定位。

        v5.4 架构变更：玩家列表位置恒定，日常定位改为 `_row_centers()` 纯比例
        计算（见 `_tick`）。抓帧检测只在「首次显示」和「客户端分辨率变化」时
        跑一次，把检测值与比例值比对，偏差过大就告警提示重新标定 —— 但**绝不
        用检测值覆盖比例值**，否则又会回到「时好时坏」。
        """
        try:
            if payload.get('key') != self._anchor_rect:
                return
            if payload.get('gen') != getattr(self, '_detect_gen', 0):
                return          # 已被 clear_rows 作废的在途结果
            rows = payload.get('rows') or []
            if not rows or not self._anchor_rect:
                return
            left, top, right, bottom = self._anchor_rect
            w, h = max(1, right - left), max(1, bottom - top)
            self._run_calibration(rows, w, h)
        except Exception as e:
            print(f'[TeamFloat] 校准失败: {type(e).__name__}: {e}')

    def _run_calibration(self, rows, w, h):
        """把一次抓帧检测结果与固定比例比对，只告警、不覆盖。"""
        if len(rows) < 2:
            return
        cys = sorted(r['cy'] for r in rows)
        det_first, det_step = cys[0], cys[-1] - cys[0]
        det_step = det_step / max(1, len(cys) - 1)
        exp_first, exp_step = self._row_centers(w, h, len(cys))
        d_first = abs(det_first - exp_first)
        d_step = abs(det_step - exp_step)
        if d_first > CALIB_TOL_PX or d_step > CALIB_TOL_PX:
            print('[TeamFloat] 校准偏差: 首行 %.1f vs %.1f (Δ%.1f) · '
                  '行距 %.1f vs %.1f (Δ%.1f) —— 沿用比例值，建议重新标定比例'
                  % (det_first, exp_first, d_first, det_step, exp_step, d_step))
        else:
            print('[TeamFloat] 校准通过: 首行 Δ%.1f · 行距 Δ%.1f（比例准确）'
                  % (d_first, d_step))

    @staticmethod
    def _row_centers(w, h, n):
        """按固定比例算 n 行玩家头像的 (首行中心 y, 行间距)。

        v5.4 核心：玩家列表**垂直居中**（三图实测整体中心 = 0.4082H，
        单人自定义「就是中间位置」印证了居中）。所以第 1 行 =
        中心 − (n−1)×step/2，n=1 时正好落在中心。
        """
        step = h * ROW_STEP_RATIO
        center = h * LIST_CENTER_RATIO
        first = center - (n - 1) * step / 2.0
        return first, step

    def _calc_geometry(self, w, h, n):
        """算出浮层的 (x, y, 宽, 高)（客户区内相对坐标）。"""
        first_cy, step = self._row_centers(w, h, n)
        last_cy = first_cy + step * (n - 1)
        icon_right = w * ICON_RIGHT_RATIO
        px = icon_right + h * PANEL_GAP_RATIO
        py = first_cy - PANEL_ROW_H / 2.0 - PANEL_PAD_Y
        ph = (last_cy - first_cy) + PANEL_ROW_H + PANEL_PAD_Y * 2
        return int(round(px)), int(round(py)), PANEL_W, int(round(ph))

    def _place_and_paint(self):
        """v5.4: 纯比例定位 —— 无检测、无拟合、无抖动。"""
        rect = self._anchor_rect
        data = self._rows_data
        if not rect or not data:
            return
        left, top, right, bottom = rect
        w, h = max(1, right - left), max(1, bottom - top)

        px, py, pw, ph = self._calc_geometry(w, h, len(data))
        # 夹紧：右缘/下缘不许越出客户端窗口
        px = min(px, w - pw - 4)
        px = max(px, 4)
        if py + ph > h - 4:
            py = max(4, h - ph - 4)

        step = h * ROW_STEP_RATIO
        self.setFixedSize(pw, ph)
        self.move(self._physical_to_logical(left + px, top + py))
        self._layout_labels(step)

        if not self.isVisible():
            self.show()
        else:
            self.update()

    def _place_and_paint_for_grab(self):
        """离屏预览用：只布局不 show（窗口几何照算，供 grab() 渲染）。"""
        rect = self._anchor_rect
        data = self._rows_data
        if not rect or not data:
            return
        left, top, right, bottom = rect
        w, h = max(1, right - left), max(1, bottom - top)
        px, py, pw, ph = self._calc_geometry(w, h, len(data))
        px = min(px, w - pw - 4)
        px = max(px, 4)
        if py + ph > h - 4:
            py = max(4, h - ph - 4)
        self.setFixedSize(pw, ph)
        self.move(self._physical_to_logical(left + px, top + py))
        self._layout_labels(h * ROW_STEP_RATIO)

    def _layout_labels(self, row_step):
        """按数据行数逐个摆放标签（v5.3.9：不再依赖锚点个数）。

        窗口顶部 = first_cy - PANEL_ROW_H/2 - PANEL_PAD_Y，
        第 i 行头像中心在窗口内 y = i*row_step + PANEL_ROW_H/2 + PANEL_PAD_Y，
        标签顶部 = 该值 - PANEL_ROW_H/2 = i*row_step + PANEL_PAD_Y。
        """
        for i, lbl in enumerate(self._row_labels):
            if i < len(self._rows_data):
                y_rel = int(round(i * row_step + PANEL_PAD_Y))
                lbl.setGeometry(8, y_rel, PANEL_W - 16, PANEL_ROW_H)
                lbl.setText(self._format_row(self._rows_data[i]))
                lbl.setVisible(True)
            else:
                lbl.setVisible(False)

    @staticmethod
    def _format_row(r):
        title = str(r.get('title') or '')
        # 浮层底是深色半透明，文字用浅色；本机行用品牌亮青色强调
        title_color = '#4DD0C8' if r.get('is_me') else '#ECF2F1'
        weight = '700' if r.get('is_me') else '600'
        wr = r.get('win_rate')
        kda = r.get('kda')
        has_wr = isinstance(wr, (int, float))
        has_kda = isinstance(kda, (int, float))
        # v5.3.5: 标签由 worker 下发（海斗胜率/胜率、海斗战力/综合评分）
        win_label = str(r.get('win_label') or '胜率')
        score_label = str(r.get('score_label') or '综合评分')
        if not has_wr and not has_kda:
            fetch = r.get('fetch')
            stats = '查询失败' if fetch == 'failed' else '无战绩'
        else:
            wr_s = ('%.0f%%' % wr) if has_wr else '--'
            kda_s = ('%.2f' % kda) if has_kda else '--'
            score = str(r.get('score_text') or '--')
            stats = f'{win_label}{wr_s} · KDA{kda_s} · {score_label}{score}'
        return (
            f'<span style="font-size:13px;color:{title_color};'
            f'font-weight:{weight};">{title}</span><br>'
            f'<span style="font-size:11px;color:#B8C4C2;">{stats}</span>'
        )

    def _physical_to_logical(self, px, py):
        """Win32 物理像素 → Qt 逻辑坐标（多屏 DPI 安全）。

        QScreen.geometry() 返回逻辑坐标；物理 = 逻辑 × devicePixelRatio。
        遍历所有屏，找到物理矩形包含该点的屏，再按 DPR 反算逻辑坐标。
        """
        screens = QGuiApplication.screens()
        if not screens:
            return QPoint(px, py)
        for scr in screens:
            g = scr.geometry()
            dpr = max(0.25, float(scr.devicePixelRatio() or 1.0))
            if g.x() * dpr <= px <= (g.x() + g.width()) * dpr and \
               g.y() * dpr <= py <= (g.y() + g.height()) * dpr:
                lx = round(g.x() + (px - g.x() * dpr) / dpr)
                ly = round(g.y() + (py - g.y() * dpr) / dpr)
                return QPoint(lx, ly)
        # 不在任何屏的物理范围内（跨屏缝隙）：退回主屏换算
        scr = screens[0]
        g = scr.geometry()
        dpr = max(0.25, float(scr.devicePixelRatio() or 1.0))
        return QPoint(round((px - g.x() * dpr) / dpr + g.x()),
                      round((py - g.y() * dpr) / dpr + g.y()))

    # ---------- 绘制 ----------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.fillPath(path, QColor(*PANEL_BG))
        p.setPen(QColor(*PANEL_BORDER))
        p.drawPath(path)
        p.end()
