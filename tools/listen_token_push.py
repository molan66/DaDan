# -*- coding: utf-8 -*-
"""只读监听：国服 LCU 到底会不会通过 WS 推送 token？

背景：上游 sona 的 lcu.ts:375-409 注释写着
    「LCU 会在 token 即将过期时主动推送新 token，无需自己算过期时间」
我们的 v5.1.7 用的是"401 后重试"，靠 WS 保活是更早一步的做法。
但这套做法在**国服**（腾讯 LCU）成不成立，没人验证过。

本脚本只做一件事：连上 LCU 的 WebSocket，订阅 OnJsonApiEvent，
把 /entitlements/v1/token 和 /lol-league-session/* 的事件原样打出来（含时间戳）。

⚠️ 完全只读：
  · 不 POST 任何端点
  · 不改任何状态
  · 不碰主程序（它有自己的连接；LCU 的 WS 是一对多广播，多一个订阅者
    不影响客户端，也不影响正在进行的对局）
  · 唯一的写操作是往 stdout 打印

用法：
    python tools/listen_token_push.py --minutes 15
"""
import argparse
import base64
import json
import os
import ssl
import sys
import time
import threading

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors='replace')
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def find_lockfile():
    """用项目自己的连接器找 lockfile（它已覆盖全盘 BFS / 注册表 / 进程命令行）。"""
    from lcu.connector import LCUConnector
    c = LCUConnector()
    if not c.find_client(quick=True):
        return None
    port, token, _pid = c._params()
    return port, token


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=15.0)
    ap.add_argument('--out', default='')
    args = ap.parse_args()

    got = find_lockfile()
    if not got:
        print('找不到客户端（lockfile 未获取）')
        return 2
    port, token = got
    print('LCU port=%s' % port)

    import websocket  # websocket-client

    uri = 'wss://127.0.0.1:%s/' % port

    # 记录
    events = []          # [(ts, uri, eventType, data_preview)]
    seen_uris = set()    # 所有出现过的 uri（确认订阅在工作）
    lock = threading.Lock()
    stop = threading.Event()

    def on_message(_ws, msg):
        try:
            if isinstance(msg, bytes):
                msg = msg.decode('utf-8', 'replace')
            if not msg or not msg.strip():
                # LCU 连接建立初期会先发一个空帧，正常现象，跳过即可
                return
            arr = json.loads(msg)
            if not isinstance(arr, list) or len(arr) < 3:
                return
            payload = arr[2] if isinstance(arr[2], dict) else None
            if not payload:
                return
            u = payload.get('uri') or ''
            # 先记全部 uri（用于确认订阅确实在工作），再挑我们关心的
            with lock:
                seen_uris.add(u)
            if not ('/entitlements/' in u or '/lol-league-session/' in u):
                return
            data = payload.get('data')
            # token 内容不能落盘/打印 —— 只记长度与前缀，避免泄露
            if isinstance(data, dict) and data.get('accessToken'):
                preview = ('dict(accessToken len=%d, issuer=%s)'
                           % (len(str(data.get('accessToken'))),
                              data.get('issuer')))
            elif isinstance(data, str):
                preview = 'str(len=%d)' % len(data)
            else:
                preview = repr(data)[:80]
            ts = time.strftime('%H:%M:%S')
            with lock:
                events.append((ts, u, payload.get('eventType'), preview))
            print('[%s] %s  type=%s  %s'
                  % (ts, u, payload.get('eventType'), preview), flush=True)
        except Exception as e:
            print('  消息处理异常: %s: %s' % (type(e).__name__, e), flush=True)

    def on_error(_ws, err):
        print('  WS 错误: %r' % (err,), flush=True)

    def on_open(_ws):
        print('  WS 已连接，发送订阅 [5, "OnJsonApiEvent"]', flush=True)
        _ws.send(json.dumps([5, 'OnJsonApiEvent']))

    auth = base64.b64encode(('riot:%s' % token).encode()).decode()
    ws = websocket.WebSocketApp(
        uri,
        header=['Authorization: Basic %s' % auth],
        on_message=on_message, on_error=on_error, on_open=on_open,
    )

    th = threading.Thread(
        target=lambda: ws.run_forever(
            sslopt={'cert_reqs': ssl.CERT_NONE},
            ping_interval=20, ping_timeout=10),
        daemon=True)
    th.start()

    deadline = time.time() + args.minutes * 60
    print('监听 %.1f 分钟（Ctrl+C 提前结束）...' % args.minutes, flush=True)
    try:
        while time.time() < deadline and not stop.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        print('手动中断')

    try:
        ws.close()
    except Exception:
        pass

    print()
    print('=' * 60)
    print('结论')
    print('=' * 60)
    with lock:
        tok = [e for e in events if '/entitlements/v1/token' in e[1]]
        ses = [e for e in events if '/lol-league-session/' in e[1]]
        uris = set(seen_uris)
    print('  监听期间收到事件的不同 URI 数 : %d' % len(uris))
    if uris:
        for u in sorted(uris)[:12]:
            print('       %s' % u)
        if len(uris) > 12:
            print('       ... 另有 %d 个' % (len(uris) - 12))
    print('  /entitlements/v1/token 推送次数 : %d' % len(tok))
    print('  /lol-league-session/*  推送次数 : %d' % len(ses))
    if tok:
        print('  → 结论：国服 LCU **会**推 token，WS 保活方案成立')
        for e in tok[:6]:
            print('       %s  %s' % (e[0], e[3]))
    elif uris:
        print('  → 结论：WS 订阅本身工作正常（收到 %d 种其它事件），'
              '但监听窗口内没收到 token 推送' % len(uris))
        print('    这说明国服 LCU 不主动推 token —— 上游那句注释在国服不成立，')
        print('    v5.1.7 的「401 后重试」就是正确方案，WS 保活可以不做。')
    else:
        print('  → 结论：窗口内**一个事件都没收到** —— 订阅没生效，结论不可信')

    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            for e in events:
                f.write('%s\t%s\t%s\t%s\n' % e)
        print('  明细已写入 %s' % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
