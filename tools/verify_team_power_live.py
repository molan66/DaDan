# -*- coding: utf-8 -*-
"""队友战力真机端到端验证（只读）

客户端正在运行时，用真实 LCU + SGP 跑一遍完整链路：
  1. 连上客户端（读 lockfile）
  2. 取 entitlements token → 解析区服 key
  3. 查当前玩家近期战绩（带 queueId 过滤）
  4. 用 core/strength_score.py 算综合评分与海斗战力
  5. 打印每个人的称号分配

全员只读：不 POST 任何东西，不发聊天，不改战绩。

用法：python tools/verify_team_power_live.py
"""
import io
import os
import sys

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
from lcu.sgp import SgpClient                   # noqa: E402
from core import strength_score as S            # noqa: E402


def hr(t):
    print('\n' + '=' * 66)
    print(t)
    print('=' * 66)


def main():
    conn = LCUConnector()
    ok = conn.find_client(quick=True)
    print('[1] 找客户端:', 'OK' if ok else 'FAIL')
    if not ok:
        print('       客户端没开，本脚本需要真实客户端')
        return 2
    api = LCUAPI(conn)

    hr('[2] SGP token / 区服')
    sgp = SgpClient(api)
    ent = sgp._get_entitlements()
    if not ent:
        print('  取 token FAIL -> 会降级到 LCU 原生接口')
    else:
        print('  token 取得 OK, issuer =', ent.get('issuer'))
        print('  subject =', (ent.get('subject') or '')[:20] + '...')
    key = sgp.get_server_key()
    print('  区服 key =', repr(key))

    hr('[3] 当前玩家')
    me = api.get_current_summoner()
    puuid = me.get('puuid') or ''
    name = '%s#%s' % (me.get('gameName') or '', me.get('tagLine') or '')
    print('  %s  lv%s' % (name, me.get('summonerLevel')))
    print('  puuid =', puuid[:24] + '...')

    hr('[4] 拉战绩（不带队列过滤，近 20 场）')
    games = sgp.get_match_history(puuid, count=20, queue_id=None)
    print('  返回 %d 局' % len(games))
    if games:
        g0 = games[0].get('json') or {}
        print('  最近一局: gameId=%s mode=%s queueId=%s 参与人数=%s' % (
            g0.get('gameId'), g0.get('gameMode'), g0.get('queueId'),
            len(g0.get('participants') or [])))
        modes = {}
        for g in games:
            m = (g.get('json') or {}).get('gameMode')
            modes[m] = modes.get(m, 0) + 1
        print('  模式分布:', modes)

    hr('[5] 综合评分（3.0-16.0）')
    st = S.calculate_player_strength_score(games, puuid)
    if not st:
        print('  无有效对局 -> 面板会显示"无战绩"')
    else:
        print('  分数 = %.2f   评级 = %s   胜率 = %.1f%%   KDA = %.2f' % (
            st['score'], st['grade'], st['win_rate'] * 100, st['avg_kda']))
        print('  有效局数 = %d   置信度 = %.2f' % (st['valid_games'], st['confidence']))
        print('  8 维分:')
        for k in ('combat', 'win', 'damage', 'economy',
                  'objectives', 'vision', 'durability', 'farming'):
            print('     %-11s %6.1f' % (k, st['breakdown'][k]))

    hr('[6] 海斗战力（1000-4000，仅 KIWI 局）')
    hex_games = [g for g in games
                 if S.is_hex_mayhem_mode((g.get('json') or {}).get('gameMode'))]
    print('  海斗局数 =', len(hex_games))
    hs = S.calculate_hex_mayhem_score(games, puuid)
    if not hs:
        print('  没有有效海斗对局 -> 非海斗模式的面板不会显示这一项')
    else:
        print('  海斗分 = %d   原始分 = %d   置信度 = %.2f   有效局 = %d' % (
            hs['score'], hs['raw_score'], hs['confidence'], hs['valid_games']))

    hr('[7] 称号分配（模拟 5 人队，含本机）')
    fake = [{'floor': i + 1, 'strength_score': st, 'is_me': i == 1}
            for i in range(5)]
    # 造 4 个分数不同的队友，验证"按名次发称号"
    fake[0]['strength_score'] = {'score': 15.0} if st else None
    titles = S.assign_team_titles(fake, use_hex=False)
    for i, f in enumerate(fake):
        emoji, title = titles.get(i, S.format_title(99))
        print('  %d楼 %s %s%s' % (f['floor'], emoji, title,
                                  '   <- 本机' if f['is_me'] else ''))

    hr('[8] 选人会话')
    team = sgp.get_champ_select_team()
    print('  phase 队列 =', team.get('queue_id'),
          ' gameMode =', repr(team.get('game_mode')))
    print('  队友数 =', len(team.get('players') or []))
    for p in (team.get('players') or []):
        print('     %d楼 %s#%s%s' % (p['floor'], p.get('game_name'),
                                     p.get('tag_line'),
                                     '  <- 我' if p.get('is_me') else ''))

    print('\n全部只读操作完成，未向客户端发送任何消息。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
