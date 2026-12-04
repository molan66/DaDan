"""队友浮层离屏渲染截图（v5.3）

不连客户端、不发任何请求 —— 用固定的假数据 + 模拟锚点把独立浮层画出来存 PNG，
用于肉眼核对浮层观感（行宽、对齐、本机高亮）。

用法（项目根目录）：
    python tools/shot_team_power.py
输出：
    _shots/team_float_<时间戳>.png
"""

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# 离屏环境无字体（families=0），文本渲染为空白 —— 必须用 windows 平台；
# 窗口不 show()，只 grab()，不会在屏幕上闪窗。
os.environ.setdefault('QT_QPA_PLATFORM', 'windows')


def main():
    from PyQt5.QtWidgets import QApplication
    from PyQt5.QtGui import QFont
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setFont(QFont('Microsoft YaHei UI', 10))

    from ui.team_float import TeamFloatWindow

    samples = {
        'hex': ([
            {'floor': 1, 'title': '🐂 纯牛马', 'win_rate': 50.0, 'kda': 3.37,
             'score_text': '2219', 'is_me': False},
            {'floor': 2, 'title': '🐴 下等马', 'win_rate': 45.0, 'kda': 3.17,
             'score_text': '2480', 'is_me': True},
            {'floor': 3, 'title': '🦄 千里马', 'win_rate': 50.0, 'kda': 3.77,
             'score_text': '3003', 'is_me': False},
            {'floor': 4, 'title': '🏇 上等马', 'win_rate': 40.0, 'kda': 3.83,
             'score_text': '2955', 'is_me': False},
            {'floor': 5, 'title': '🐎 中等马', 'win_rate': 75.0, 'kda': 5.32,
             'score_text': '2871', 'is_me': False},
        ],),
        'partial': ([
            {'floor': 1, 'title': '🦄 千里马', 'win_rate': 62.0, 'kda': 4.1,
             'score_text': '14.2', 'is_me': True},
            {'floor': 2, 'title': '🆕 萌新上线', 'is_me': False},
            {'floor': 3, 'title': '🐎 中等马', 'win_rate': None, 'kda': None,
             'score_text': '--', 'fetch': 'failed', 'is_me': False},
        ],),
    }

    outdir = os.path.join(ROOT, '_shots')
    os.makedirs(outdir, exist_ok=True)
    ts = time.strftime('%Y%m%d_%H%M%S')

    # 模拟 A 图真值锚点（5 头像 cy 76/156/236/316/390, icon_right=188, h≈60）
    ANCHOR_5 = [
        {'cy': 76, 'top': 47, 'bottom': 106, 'icon_right': 188},
        {'cy': 156, 'top': 127, 'bottom': 186, 'icon_right': 188},
        {'cy': 236, 'top': 207, 'bottom': 266, 'icon_right': 188},
        {'cy': 316, 'top': 287, 'bottom': 346, 'icon_right': 188},
        {'cy': 390, 'top': 367, 'bottom': 412, 'icon_right': 188},
    ]
    ANCHOR_3 = ANCHOR_5[:3]

    for name, (rows,) in samples.items():
        fw = TeamFloatWindow()
        fw.setWindowFlags(fw.windowFlags() | 0x00000800)  # 离屏不显示也能 grab
        fw._anchor_rect = (320, 156, 1600, 876)
        fw._anchor_rows = ANCHOR_5 if len(rows) >= 5 else ANCHOR_3
        fw._rows_data = rows
        fw._place_and_paint_for_grab()
        app.processEvents()

        path = os.path.join(outdir, 'team_float_%s_%s.png' % (name, ts))
        pix = fw.grab()
        print('[截图] %s -> %s (%sx%s) saved=%s' % (
            name, path, pix.width(), pix.height(), pix.save(path, 'PNG')))
        fw.close()


if __name__ == '__main__':
    main()
