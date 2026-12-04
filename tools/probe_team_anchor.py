# -*- coding: utf-8 -*-
"""锚点检测标定探针（v5.3）：对任意客户端窗口/截图跑 detect_rows，输出标注帧。

用法：
    python tools/probe_team_anchor.py            # 抓活体客户端
    python tools/probe_team_anchor.py <图.png>   # 用本地截图（例如用户给的选人截图）

输出：
    _shots/team_anchor_<时间戳>.png —— 原帧 + 检出的行框（青色）+ 浮层模拟位置（红框）
"""
import os
import sys
import time

# GBK 控制台打印 emoji（❌ 等）会 UnicodeEncodeError —— 本项目已踩过同类坑
# （v5.1.9 修过 main.py 的 emoji print）。这里统一降级为 replace，不因一行日志中断。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def main():
    from ui.team_float import (grab_client_bgra, detect_rows_bgra,
                               GAP_ICON_RATIO, PANEL_W, PANEL_ROW_H, PANEL_PAD_Y)

    if len(sys.argv) > 1:
        # 本地截图路径
        from PIL import Image
        img = Image.open(sys.argv[1]).convert('RGB')
        w, h = img.size
        bgra = img.tobytes('raw', 'BGRX')
        left = top = 0
        right, bottom = w, h
        src = sys.argv[1]
    else:
        from lcu.clicker import find_client_windows
        rects = find_client_windows()
        if not rects:
            print('❌ 找不到 LOL 客户端窗口（客户端可能最小化/没启动）')
            return 1
        r = rects[0]
        left, top, right, bottom = r['left'], r['top'], r['right'], r['bottom']
        w, h, bgra = grab_client_bgra(left, top, right, bottom)
        src = 'live %dx%d @(%d,%d)' % (w, h, left, top)

    rows = detect_rows_bgra(bgra, w, h)
    print('源: %s' % src)
    print('检出 %d 行:' % len(rows))
    for row in rows:
        print('  cy=%d  y=%d..%d  icon_right=%d' %
              (row['cy'], row['top'], row['bottom'], row['icon_right']))

    # 标注帧（用 PIL 画框；仅诊断脚本用 PIL，主程序不依赖）
    try:
        from PIL import Image, ImageDraw
        img = Image.frombytes('RGB', (w, h), bgra, 'raw', 'BGRX')
        d = ImageDraw.Draw(img)
        if rows:
            icon_right = max(r['icon_right'] for r in rows)
            icon_h = max(1, rows[0]['bottom'] - rows[0]['top'] + 1)
            gap = int(icon_h * GAP_ICON_RATIO)
            fx = icon_right + gap
            fy0 = rows[0]['cy'] - PANEL_ROW_H // 2 - PANEL_PAD_Y
            fy1 = rows[-1]['cy'] + PANEL_ROW_H // 2 + PANEL_PAD_Y
            d.rectangle([fx, fy0, fx + PANEL_W, fy1], outline=(255, 80, 80), width=2)
            for r in rows:
                d.rectangle([r['icon_right'] - 62, r['top'],
                             r['icon_right'] + 2, r['bottom']],
                            outline=(77, 208, 200), width=2)
        outdir = os.path.join(ROOT, '_shots')
        os.makedirs(outdir, exist_ok=True)
        out = os.path.join(outdir, 'team_anchor_%s.png' % time.strftime('%H%M%S'))
        img.save(out)
        print('标注帧: %s（青=头像框  红=浮层落点）' % out)
    except ImportError:
        print('（本机无 PIL，跳过标注帧输出）')


if __name__ == '__main__':
    sys.exit(main() or 0)
