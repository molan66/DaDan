# -*- coding: utf-8 -*-
"""真机验证 token 主动刷新（④）—— 这是国服唯一可靠的保活手段。

做法（全部只读 + 本地缓存操作，不向 LCU 发任何写请求）：
  1. 连上真客户端，取真实 token，读出它的 exp
  2. 场景 A：把缓存里的 token 换成"还剩 600 秒"的假 exp → 不该重取
  3. 场景 B：把缓存里的 token 换成"只剩 10 秒"的假 exp → 必须重取
  4. 场景 C：把缓存清空 → 必须重取
  5. 场景 D：连续 3 次 get_match_history（模拟 5 人查询），确认只换一次 token
  6. 收尾：确认真实 token 仍然可用（能被 SGP 接受）

用法：python tools/verify_token_refresh_live.py
"""
import base64
import json
import os
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lcu.connector import LCUConnector          # noqa: E402
from lcu.api import LCUAPI                      # noqa: E402
from lcu.sgp import SgpClient, EXPIRY_MARGIN_S  # noqa: E402


def make_jwt(exp):
    h = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b'=').decode()
    p = base64.urlsafe_b64encode(
        json.dumps({'exp': exp}).encode()).rstrip(b'=').decode()
    return '%s.%s.sig' % (h, p)


def main():
    conn = LCUConnector()
    if not conn.find_client(quick=True):
        print('客户端没开，跳过')
        return 2
    api = LCUAPI(conn)
    cli = SgpClient(api)
    puuid = api.get_current_summoner()['puuid']

    real = cli._get_entitlements()
    if not real:
        print('取不到真实 token')
        return 1
    exp = cli.parse_jwt_exp(real['accessToken'])
    now = time.time()
    print('真实 token: exp 剩余 %.0f 秒' % (exp - now))
    print('主动刷新余量 EXPIRY_MARGIN_S = %.0f 秒' % EXPIRY_MARGIN_S)

    # 用一个计数器包住 _get_entitlements 来数"真正重取了几次"
    orig_get = cli._get_entitlements
    counter = {'n': 0}

    def counting(force=False):
        if force:
            counter['n'] += 1
        return orig_get(force=force)

    cli._get_entitlements = counting

    print('\n=== A: token 还剩 600s → 不该重取 ===')
    cli._store_entitlements({'accessToken': make_jwt(int(now) + 600),
                             'issuer': real.get('issuer')})
    counter['n'] = 0
    cli._refresh_if_expiring()
    print('  重取次数 = %d  %s' % (counter['n'], 'OK' if counter['n'] == 0 else 'FAIL'))

    print('\n=== B: token 只剩 10s → 必须重取 ===')
    cli._store_entitlements({'accessToken': make_jwt(int(now) + 10),
                             'issuer': real.get('issuer')})
    counter['n'] = 0
    cli._refresh_if_expiring()
    print('  重取次数 = %d  %s' % (counter['n'], 'OK' if counter['n'] == 1 else 'FAIL'))
    print('  重取后 exp 剩余 %.0f 秒（应恢复到约 600）'
          % (cli._expires_at - time.time()))

    print('\n=== C: 缓存清空 → 必须重取 ===')
    cli._store_entitlements(None)
    counter['n'] = 0
    cli._refresh_if_expiring()
    print('  重取次数 = %d  %s' % (counter['n'], 'OK' if counter['n'] == 1 else 'FAIL'))

    print('\n=== D: 连续 3 次查询（模拟 5 人查询）→ 只应换 1 次 token ===')
    cli._store_entitlements(None)     # 从空开始
    counter['n'] = 0
    t0 = time.time()
    for i in range(3):
        got = cli.get_match_history(puuid, count=2, queue_id=2400)
        print('  第 %d 次: 返回 %d 局' % (i + 1, len(got)))
    print('  重取次数 = %d（期望 1：第一次拉取后就该复用）' % counter['n'])
    print('  耗时 %.1fs' % (time.time() - t0))

    print('\n=== E: 收尾确认真实 token 仍可用 ===')
    cli._entitlements = None
    cli._expires_at = 0.0
    got = cli.get_match_history(puuid, count=3, queue_id=2400)
    print('  用新拉取的 token 查询 → 返回 %d 局 %s'
          % (len(got), 'OK' if got else 'FAIL'))
    print('  当前缓存 exp 剩余 %.0f 秒' % (cli._expires_at - time.time()))

    print('\n全部只读，未向 LCU 发送任何写请求。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
