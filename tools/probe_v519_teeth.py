# -*- coding: utf-8 -*-
"""v5.1.9 修复护栏验证 —— 故意放回缺陷, 确认探针会判红。

只读检查源码关键字, 不重跑全部逻辑(避免每次几十秒)。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print(f'  [{"PASS" if cond else "FAIL"}] {name}' + (f'  {detail}' if detail else ''))


def read_text(rel):
    with open(os.path.join(_ROOT, rel), encoding='utf-8') as f:
        return f.read()


# 1) C1: 若改回 int(timer.get(..., 0)), None 会再崩 —— 源码必须不含裸 int(...get(...,0))
sc = read_text('core/script_core.py')
check('C1 护栏: 已不再裸 int(timer.get(...,0))',
      "int(timer.get('timeLeftInPhase', 0))" not in sc)

# 2) C5: 采集失败必须不缓存 —— 源码必须含 parsed_ok 守卫
lic = read_text('core/licensing.py')
check('C5 护栏: parsed_ok 守卫存在', 'parsed_ok' in lic and 'if parsed_ok:' in lic)

# 3) L1: 401 必须单独留痕 —— 源码必须在 4xx 静默前拦截 401/403
api = read_text('lcu/api.py')
check('L1 护栏: 401/403 先于 4xx 静默',
      "msg.startswith('API错误 [401')" in api and "_note_optional_once" in api)

# 4) U1: 玻璃失败必须不标已应用 —— 基类必须检查返回值
wb = read_text('ui/window_base.py')
check('U1 护栏: 玻璃成功才置位', "ok = self._glass_apply_core() is not False" in wb)

# 5) M1: 探活失败必须尊重 WS 权威
main = read_text('main.py')
check('M1 护栏: 探活失败分支带 ws 保护', 'and not self._ws_confirmed_connected():' in main)

# 6) M3: 迟到队友战力必须被阶段校验丢弃
check('M3 护栏: 迟到结果阶段校验', "current_phase != 'ChampSelect'" in main)

print()
print(f'护栏验证: {len(PASS)} 通过 / {len(FAIL)} 失败')
for f in FAIL:
    print('  失败:', f)
sys.exit(1 if FAIL else 0)
