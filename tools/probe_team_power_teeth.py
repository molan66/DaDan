"""护栏有牙验证（v5.2 队友战力）

只做一件事：**把缺陷故意放回去，确认测试会判红**，然后逐字节还原。

五种破坏，每种都必须让 tests/test_team_power.py 判红：
  ① 开关关掉仍然触发查询（"用户没开就偷偷打 SGP"）
  ② 去掉 inflight 去重（同一批队友被拉两遍 SGP）
  ③ 窗口不加高（面板内容被裁，用户看不到第 4~5 行）
  ④ 称号改成按胜率发（而不是按分数名次 —— 上游语义是名次）
  ⑤ 把小窗面板换成"发聊天框"（回到上游行为，违反用户明确要求）

每轮：备份 → 破坏 → 跑测试 → 必须 FAILED → 还原 → 校验 sha256 → 再跑必须 OK。
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

# 控制台是 GBK, 打印 ✓/✗ 会 UnicodeEncodeError —— 本脚本所有输出只用 ASCII 记号的
# 中文, 并在入口处兜一层（出错时退回 replace, 不因为一行日志把验证打断）。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

TARGETS = {
    'main': os.path.join(ROOT, 'main.py'),
    'overlay': os.path.join(ROOT, 'ui', 'overlay_window.py'),
    'float': os.path.join(ROOT, 'ui', 'team_float.py'),
    'score': os.path.join(ROOT, 'core', 'strength_score.py'),
    'sgp': os.path.join(ROOT, 'lcu', 'sgp.py'),
    'api': os.path.join(ROOT, 'lcu', 'api.py'),
}


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def run_tests():
    """跑队友战力测试，返回 (passed, tail)。"""
    env = dict(os.environ)
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    p = subprocess.run(
        [PY, '-m', 'unittest', 'tests.test_team_power'],
        cwd=ROOT, env=env, capture_output=True, text=True,
        encoding='utf-8', errors='replace')
    out = (p.stdout or '') + (p.stderr or '')
    return p.returncode == 0, out.strip().splitlines()[-3:]


def break_and_verify(name, path, old, new, expect_red=True):
    """把 old 换成 new（必须命中唯一一次），跑测试，还原并校验 sha256。"""
    backup = path + '.probe_bak'
    orig_hash = sha256(path)
    shutil.copy2(path, backup)
    try:
        with open(path, encoding='utf-8') as f:
            src = f.read()
        cnt = src.count(old)
        if cnt != 1:
            # 锚点没命中 = 这条护栏没法验证，必须报失败而不是静默跳过 ——
            # 静默跳过会让"改了源码后探针失效"变成看不见的事故
            return (f'[SKIP ✗] {name}: 锚点命中 {cnt} 次（应为 1）。'
                    f'探针需要更新，否则这条护栏等于没验证'), False
        with open(path, 'w', encoding='utf-8') as f:
            f.write(src.replace(old, new))
        # 清字节码缓存 —— 同秒内改→跑→还原会让 Python 误用旧 pyc（本项目踩过）
        for d, _, files in os.walk(ROOT):
            if '__pycache__' in d:
                for fn in files:
                    try:
                        os.remove(os.path.join(d, fn))
                    except OSError:
                        pass
        passed, tail = run_tests()
        verdict = 'RED (判红 ✓)' if not passed else 'GREEN (未判红 ✗)'
        ok = (not passed) if expect_red else passed
        return f'[{verdict}] {name}\n      ' + '\n      '.join(tail), ok
    finally:
        shutil.copy2(backup, path)
        os.remove(backup)
        restored = sha256(path) == orig_hash
        if not restored:
            raise RuntimeError(f'{name}: 还原失败！sha256 不一致 {path}')


def main():
    cases = [
        # ① 开关关掉仍然触发
        ('① 开关关闭仍触发查询', TARGETS['main'],
         '            if not enabled or not self._team_float:\n                return',
         '            if not self._team_float:\n                return'),
        # ② 去掉 inflight 去重
        ('② 去掉在途去重', TARGETS['main'],
         '            with self._team_power_lock:\n                if self._team_power_inflight:\n                    return\n                self._team_power_inflight = True',
         '            self._team_power_inflight = True'),
        # ③ 离开选人时不清浮层（旧锚点指 OVERLAY_TEAM_H 已随 v5.3 浮层改造删除）
        ('③ 离开选人不清浮层', TARGETS['main'],
         '            if self._team_float:\n                self._team_float.clear_rows()',
         '            pass'),
        # ④ 称号改按胜率（破坏"按名次"语义）
        ('④ 称号改按胜率而非名次', TARGETS['score'],
         "        src = p.get('hex_mayhem_score') if use_hex else p.get('strength_score')",
         "        src = {'score': p.get('win_rate') or 0}"),
        # ⑤ 聊天发送绕过 post_chat 开关（回到"无条件发聊天"）
        ('⑤ 聊天发送绕过开关', TARGETS['main'],
         '            _enabled, post_chat, _count = self._team_power_setting()\n'
         '            if not post_chat:\n'
         '                return',
         '            _enabled, post_chat, _count = self._team_power_setting()\n'
         '            if False:\n'
         '                return'),
        # ⑥ 让"已算过"的路径也 emit 空结果（真实踩到过的缺陷：
        #    return 之后仍走末尾 emit，面板每秒被清空 —— 表现为"闪一下就没了"）
        ('⑥ 跳过路径仍 emit 空结果（面板被清空）', TARGETS['main'],
         '        if not should_emit:\n            return\n'
         '        try:\n'
         '            self._team_power_sig.emit(rows, hint, sig)',
         '        try:\n'
         '            self._team_power_sig.emit(rows, hint, sig)'),
        # ⑦ 换楼（顺序变、人不变）触发重拉 —— sig 不排序就会每次都重算
        ('⑦ sig 不排序（换楼就重拉战绩）', TARGETS['main'],
         "                ','.join(sorted(p.get('puuid', '') for p in players)))",
         "                ','.join(p.get('puuid', '') for p in players))"),
        # ⑧ KIWI 不归 ARAM 基线（真机缺陷：vision 0.2 / farming 14.9）
        ('⑧ KIWI 落到 UNKNOWN 基线', TARGETS['score'],
         "    if mode in ARAM_LIKE_MODES:\n        return 'ARAM'",
         "    if mode == 'ARAM':\n        return 'ARAM'"),
        # ⑨ 海斗单局不返回 kda（真机缺陷：海斗模式 KDA 永远 --）
        ('⑨ 海斗单局不返回 kda', TARGETS['score'],
         "        'kda': _hex_kda(participant),\n"
         "        'kills': int(_num(participant.get('kills'))),",
         "        'kills': int(_num(participant.get('kills'))),"),
        # ⑩ 大乱斗仍保留 vision 权重（真机缺陷：全员白扣 8%）
        ('⑩ 大乱斗保留 vision 权重', TARGETS['score'],
         "    if role == 'ARAM' and ARAM_DROP_VISION_WEIGHT:",
         "    if False and role == 'ARAM' and ARAM_DROP_VISION_WEIGHT:"),
        # ⑪ 401 不刷新 token（真机第二轮：跑十几分钟后永久 401）
        ('⑪ 401 不刷新 token', TARGETS['sgp'],
         "                if r.status_code == 401 and attempt == 0:",
         "                if False and r.status_code == 401 and attempt == 0:"),
        # ⑫ 原生降级不转结构（真机第二轮：明明 21 局却算不出分）
        ('⑫ 原生降级不转 SGP 结构', TARGETS['sgp'],
         "            return [self._map_native_game_to_sgp(g) for g in games if isinstance(g, dict)]",
         "            return games"),
        # ⑬ 查询失败显示成无战绩（掩盖鉴权故障）
        ('⑬ 查询失败显示成无战绩', TARGETS['float'],
         "            stats = '查询失败' if fetch == 'failed' else '无战绩'",
         "            stats = '无战绩'"),
        # ⑭ 不做主动提前刷新（回归到"只靠 401 兜底"）
        ('⑭ 不做主动提前刷新', TARGETS['sgp'],
         "    def _refresh_if_expiring(self):",
         "    def _refresh_if_expiring_disabled(self):"),
        # ⑮ 主动刷新不看 exp（每轮都重取，拖慢 5 人查询）
        ('⑮ 主动刷新不看 exp', TARGETS['sgp'],
         "        if ent and exp and (exp - now) > EXPIRY_MARGIN_S:\n            return",
         "        if False:\n            return"),
        # ⑯ WS 推送不更新 exp（主动刷新会拿旧 exp 误判）
        ('⑯ WS 推送不更新 exp', TARGETS['sgp'],
         "                if isinstance(data, dict) and data.get('accessToken'):\n"
         "                    self._store_entitlements(data)",
         "                if isinstance(data, dict) and data.get('accessToken'):\n"
         "                    self._entitlements = data"),
        # ⑰ 断线不清 token（换号/换区后一直 401）
        ('⑰ 断线不清 token', TARGETS['main'],
         "                self._sgp.on_disconnected()",
         "                pass"),
        # ⑱ 订阅状态不可查（订阅失败无从发现）
        ('⑱ 订阅状态不可查', TARGETS['sgp'],
         "    def is_token_subscribed(self) -> bool:",
         "    def is_token_subscribed_disabled(self) -> bool:"),
        # ⑲ 日志接管后不确认订阅状态
        ('⑲ 日志接管后不确认订阅状态', TARGETS['main'],
         "            print('[SGP] token 订阅状态: %s'",
         "            _unused = ('[SGP] token 订阅状态: %s'"),
        # ⑳ 无冷却（LCU 轮换前返回同一个旧 token 时会每轮白打请求）
        ('⑳ 刷新无冷却', TARGETS['sgp'],
         "        if cur_sig and cur_sig == last_sig and (now - last_t) < REFRESH_COOLDOWN_S:\n"
         "            return",
         "        if False:\n            return"),
    ]

    print('=' * 70)
    print('护栏有牙验证 —— 故意把缺陷放回去，确认测试判红')
    print('=' * 70)
    all_ok = True
    for name, path, old, new in cases:
        msg, ok = break_and_verify(name, path, old, new)
        print(msg)
        all_ok = all_ok and ok

    # 还原后必须重新全绿
    passed, tail = run_tests()
    print('-' * 70)
    print('[还原后] ' + ('OK ✓' if passed else '仍失败 ✗'))
    for line in tail:
        print('   ', line)
    print('=' * 70)
    if not passed:
        all_ok = False
    print('结论:', '全部护栏有牙 ✓' if all_ok else '有护栏没牙 ✗')
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main())
