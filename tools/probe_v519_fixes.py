# -*- coding: utf-8 -*-
"""v5.1.9 修改后的行为探针（纯逻辑，不起 GUI）。

用法: <python> tools\probe_v519_fixes.py
"""
import sys
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print(f'  [{"PASS" if cond else "FAIL"}] {name}' + (f'  {detail}' if detail else ''))


# C1: _emit_champ_select_info 对 timeLeftInPhase=None 不再抛异常, 回调能拿到 time_left=0
from core.script_core import ScriptCore


class _Api:
    def __init__(self):
        self.calls = []

    def get_gameflow_phase(self):
        return 'None'

    def get_champ_select_session(self):
        return None

    def stop_matchmaking(self):
        pass


class _Ws:
    def on(self, *a, **k):
        pass


core = ScriptCore(_Api(), _Ws())
core._on_champ_select_info = None
session = {
    'localPlayerCellId': 1,
    'actions': [],
    'timer': {'timeLeftInPhase': None, 'phase': 'PLANNING'},
}
try:
    locked = core._emit_champ_select_info(session, 0)
    check('C1: timeLeftInPhase=None 不抛异常', True)
except Exception as e:
    check('C1: timeLeftInPhase=None 不抛异常', False, f'{type(e).__name__}: {e}')

got = []
core._on_champ_select_info = lambda info: got.append(info)
core._emit_champ_select_info(session, 0)
check('C1: 回调执行且 time_left=0', bool(got) and got[0]['time_left'] == 0,
      f'time_left={got[0]["time_left"] if got else None}')

# C4: 空 benchChampions 回落 bench
s = {'benchChampions': [], 'bench': [1, 2, 3], 'myChampion': 0}
check('C4: 空 benchChampions 回落 bench', core._extract_session_state(s)[1] == [1, 2, 3])

# C5: collect_components 采集失败不缓存全空
from core import licensing

licensing._CACHE.clear()
with licensing._CACHE_LOCK:
    licensing._CACHE.pop('components', None)
orig = licensing.subprocess.run


def _fail(*a, **k):
    raise OSError('spawn denied')


licensing.subprocess.run = _fail
try:
    comps = licensing.collect_components()
finally:
    licensing.subprocess.run = orig
with licensing._CACHE_LOCK:
    cached = 'components' in licensing._CACHE
check('C5: 采集失败不缓存全空', not cached and comps == ['', '', '', ''],
      f'cached={cached} comps={comps}')

# L1: _get_optional 对 401 记 last_error 并留痕一次, 但仍返回 default
from lcu.connector import LCUConnector
from lcu.api import LCUAPI


class _ConnOk:
    is_connected = True
    base_url = 'https://127.0.0.1:1'
    auth = ('riot', 'x')


api = LCUAPI(_ConnOk())
# 走真实 _req 逻辑: _note_fail 在 _req 异常时计数; 探针直接注入 401 异常绕过了它。
# 这里改注入"永远 401"的 session, 让 _checked 真实走完 401→_note_fail→raise 链路。
api._s = api._s_idem  # 用同一个 session, 并替换其 send 行为
orig_send = api._s.send


def _send_401(*a, **k):
    class _R:
        status_code = 401
        text = 'token expired'

        def json(self):
            raise ValueError('no body')
    return _R()


api._s.send = _send_401
try:
    r = api._get_optional('/lol-matchmaking/v1/ready-check', default={})
finally:
    api._s.send = orig_send
check('L1: 401 仍返回 default', r == {})
check('L1: 401 计为失败', api.consecutive_failures == 1 and api.last_error == 'API错误 [401]: token expired',
      f'fails={api.consecutive_failures} last={api.last_error}')

# L3: _queue_game_mode 缓存 queues 表
from lcu.sgp import SgpClient


class _ApiQueue:
    def __init__(self):
        self.n = 0

    def get(self, ep, **kw):
        if ep == '/lol-game-queues/v1/queues':
            self.n += 1
            return [{'id': 450, 'gameMode': 'ARAM'}, {'id': 2400, 'gameMode': 'KIWI'}]
        return None


qapi = _ApiQueue()
sgp = SgpClient(qapi)
check('L3: 第一次查得 ARAM', sgp._queue_game_mode(450) == 'ARAM')
check('L3: 第二次查走缓存', sgp._queue_game_mode(2400) == 'KIWI' and qapi.n == 1,
      f'api_calls={qapi.n}')

# M3: _on_team_power_ready 阶段校验（不渲染迟到结果）
# v5.1.21 更新：_on_team_power_ready 签名已变为 (rows, hint, sig)，渲染目标是
# 独立浮层 self._team_float（不再是 self._overlay.set_team_power）。
from PyQt5.QtWidgets import QApplication
_app = QApplication.instance() or QApplication([])


class _CorePhase:
    current_phase = 'Lobby'


class _FloatRec:
    def __init__(self):
        self.rows = None

    def set_rows(self, rows):
        self.rows = rows


from main import AppController
ctrl = AppController.__new__(AppController)
# 只给本次探针需要的成员
ctrl._core = _CorePhase()
ctrl._team_float = _FloatRec()
ctrl._on_team_power_ready([{'floor': 1}], '近20场', 'sig')
check('M3: 离开选人阶段不渲染迟到结果', ctrl._team_float.rows is None)

# U5: update_settings(None) 真正重置
from ui.overlay_window import OverlayWindow
ov = OverlayWindow()
try:
    ov._settings = {'auto_queue': True}
    ov.update_settings(None)
    check('U5: update_settings(None) 重置 _settings', ov._settings == {}, f'{ov._settings}')
finally:
    ov.close()

print()
print(f'结果: {len(PASS)} 通过 / {len(FAIL)} 失败')
for f in FAIL:
    print('  失败:', f)
sys.exit(1 if FAIL else 0)
