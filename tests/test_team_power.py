"""v5.3 队友战力（独立浮层）回归测试

覆盖三块：
  ① core/strength_score.py —— 纯算法：分数范围、跳过判据、称号按名次分配
  ② lcu/sgp.py           —— 匿名 PUUID 还原、tag 拼接、（纯读取、不发送聊天）
  ③ ui/team_float.py     —— TeamFloatWindow 渲染行文本 + 小窗固定高度

⚠️ 本文件钉住一条**产品约束（v5.3 修订）**：队友数据默认只在独立浮层显示，
   **不发聊天框**；只有用户显式打开「自动发到聊天框」开关，才经 lcu/api.py 的
   `send_champ_select_message` 把 5 行合并成一条发送一次。
   对应测试是 TestNoChatMessage —— 它扫源码，确认发送只出现在开关门禁后面、
   worker 内不 POST、sgp.py 仍是纯读取。
"""

import os
import sys
import unittest

# 让 tests/ 能 import 到项目根下的 core / lcu / ui
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from core import strength_score as S  # noqa: E402
from lcu.sgp import (  # noqa: E402
    deobfuscate_champ_select_puuid, queue_id_to_tag,
)


def _participant(puuid='p1', team_id=100, **kw):
    """构造一个 SGP participant。默认是一局"中等表现"的对局。"""
    base = {
        'puuid': puuid, 'teamId': team_id, 'championId': 1,
        'kills': 5, 'deaths': 5, 'assists': 10,
        'win': True, 'timePlayed': 1800,
        'goldEarned': 12000, 'totalDamageDealtToChampions': 20000,
        'totalDamageTaken': 20000, 'damageDealtToObjectives': 5000,
        'totalMinionsKilled': 180, 'neutralMinionsKilled': 0,
        'visionScore': 20, 'wardsPlaced': 8, 'wardsKilled': 3,
        'detectorWardsPlaced': 2, 'damageSelfMitigated': 8000,
        'totalHeal': 2000, 'totalHealsOnTeammates': 0,
        'totalDamageShieldedOnTeammates': 0,
        'damageDealtToTurrets': 3000,
        'gameEndedInEarlySurrender': False, 'teamEarlySurrendered': False,
        'challenges': {},
    }
    base.update(kw)
    return base


def _game(participants=None, game_id=1, queue_id=450, mode='ARAM', duration=1800):
    """构造一局 SGP SUMMARY。participants 为空时自动造 5v5。"""
    if participants is None:
        participants = []
        for i in range(5):
            participants.append(_participant('p%d' % i, 100))
        for i in range(5):
            participants.append(_participant('e%d' % i, 200, win=False))
    return {
        'metadata': {'tags': ['q_%d' % queue_id]},
        'json': {
            'gameId': game_id, 'queueId': queue_id, 'gameMode': mode,
            'gameDuration': duration, 'participants': participants,
        },
    }


class TestScoreRangeAndBounds(unittest.TestCase):
    """分数必须落在文档承诺的区间里（区间是 UI 文案的一部分，越界会显示成怪数字）。"""

    def test_composite_score_within_display_range(self):
        games = [_game(game_id=i) for i in range(10)]
        got = S.calculate_player_strength_score(games, 'p0')
        self.assertIsNotNone(got)
        self.assertGreaterEqual(got['score'], S.DISPLAY_MIN_SCORE)
        self.assertLessEqual(got['score'], S.DISPLAY_MAX_SCORE)
        self.assertEqual(got['valid_games'], 10)
        self.assertIsInstance(got['grade'], str)

    def test_hex_score_within_range(self):
        # 海克斯大乱斗 gameMode = KIWI；用 10 人、每局 600 秒避免被时长判据跳过
        games = [_game(game_id=i, mode='KIWI', duration=900) for i in range(6)]
        got = S.calculate_hex_mayhem_score(games, 'p0')
        self.assertIsNotNone(got)
        self.assertGreaterEqual(got['score'], S.HEX_MIN_SCORE)
        self.assertLessEqual(got['score'], S.HEX_MAX_SCORE)
        self.assertEqual(got['score'], int(got['score']), '海斗分应为整数')

    def test_no_games_returns_none(self):
        self.assertIsNone(S.calculate_player_strength_score([], 'p0'))
        self.assertIsNone(S.calculate_hex_mayhem_score([], 'p0'))

    def test_hero_not_in_game_returns_none(self):
        got = S.calculate_player_strength_score([_game()], 'not-in-this-game')
        self.assertIsNone(got)


class TestSkipRules(unittest.TestCase):
    """早投降 / 有挂机队友的对局必须被跳过 —— 这两种局的数据会误导评分。"""

    def test_early_surrender_skipped(self):
        p = [_participant('p0', 100, teamEarlySurrendered=True)] + \
            [_participant('p%d' % i, 100) for i in range(1, 5)]
        game = _game(p)
        self.assertIsNone(S.calculate_game_strength_score(game, 'p0'))

    def test_afk_teammate_skipped(self):
        p = [_participant('p0', 100)] + \
            [_participant('p%d' % i, 100,
                          challenges={'hadAfkTeammate': 1}) for i in range(1, 2)] + \
            [_participant('p%d' % i, 100) for i in range(2, 5)]
        game = _game(p)
        self.assertIsNone(S.calculate_game_strength_score(game, 'p0'))

    def test_normal_game_not_skipped(self):
        game = _game()
        self.assertIsNotNone(S.calculate_game_strength_score(game, 'p0'))


class TestTeamTitles(unittest.TestCase):
    """称号按**名次**发，不看绝对分 —— 5 人队永远是 5 个不同称号。"""

    def test_titles_follow_rank(self):
        players = [
            {'strength_score': {'score': 9.0}},
            {'strength_score': {'score': 15.0}},
            {'strength_score': {'score': 12.0}},
            {'strength_score': {'score': 6.0}},
            {'strength_score': {'score': 10.0}},
        ]
        got = S.assign_team_titles(players, use_hex=False)
        # 分数最高的下标 1 → 千里马
        self.assertEqual(got[1][1], '千里马')
        self.assertEqual(got[2][1], '上等马')
        self.assertEqual(got[4][1], '中等马')
        self.assertEqual(got[0][1], '下等马')
        self.assertEqual(got[3][1], '纯牛马')

    def test_five_players_get_five_distinct_titles(self):
        players = [{'strength_score': {'score': s}} for s in (8, 9, 10, 11, 12)]
        got = S.assign_team_titles(players, use_hex=False)
        titles = [t for _, t in got.values()]
        self.assertEqual(len(titles), 5)
        self.assertEqual(len(set(titles)), 5, '5 人队不该出现重复称号')

    def test_missing_score_excluded(self):
        players = [{'strength_score': None}, {'strength_score': {'score': 10.0}}]
        got = S.assign_team_titles(players, use_hex=False)
        self.assertNotIn(0, got, '查不到分数的玩家不该参与排名')
        self.assertEqual(got[1][1], '千里马')

    def test_use_hex_reads_hex_field(self):
        players = [
            {'strength_score': {'score': 15.0}, 'hex_mayhem_score': {'score': 2000}},
            {'strength_score': {'score': 6.0}, 'hex_mayhem_score': {'score': 3500}},
        ]
        got = S.assign_team_titles(players, use_hex=True)
        self.assertEqual(got[1][1], '千里马', '海斗模式下应按 hex 分排名')

    def test_beyond_five_players_newbie(self):
        emoji, title = S.format_title(99)
        self.assertEqual(title, S.NEWBIE_TITLE)


class TestFillMissingTitles(unittest.TestCase):
    """「有分数却没分到称号」必须补位，不能渲染成「萌新上线」。

    缺陷来源（2026-12-04 用户截图）：浮窗 5 行全显示「🆕 萌新上线」，
    但每行都有真实海斗战力 2435/1569/2405/2566/2961 —— 有分却没称号，
    界面自相矛盾。调用点 `titles.get(i, format_title(99))` 的兜底恒为
    「萌新上线」，把"为什么没进排名"渲染成了"这人没打过"。
    """

    def test_scores_present_but_titles_missing_get_filled(self):
        players = [{'hex_mayhem_score': {'score': v}}
                   for v in (2435, 1569, 2405, 2566, 2961)]
        titles = {}                       # 模拟 assign 全部漏掉
        filled, unfilled = S.fill_missing_titles(players, True, titles)
        self.assertEqual(unfilled, [], '5 人 5 称号，必须全部补上')
        self.assertEqual(len(filled), 5)
        got = [titles[i][1] for i in range(5)]
        self.assertEqual(len(set(got)), 5, '补位后不能出现重复称号')
        # 分最高的（下标 4，2961）应拿最好的称号
        self.assertEqual(titles[4][1], '千里马')

    def test_no_score_still_newbie(self):
        """真没分数的人不该被凭空补称号 —— 保持「萌新上线」。"""
        players = [{'hex_mayhem_score': None}, {'hex_mayhem_score': {'score': 3000}}]
        titles = S.assign_team_titles(players, use_hex=True)
        filled, unfilled = S.fill_missing_titles(players, True, titles)
        self.assertNotIn(0, titles, '没分数的人不该进 titles')
        self.assertEqual(filled, [])

    def test_does_not_disturb_normal_assignment(self):
        """正常路径已经分好 5 个时，补位函数必须一字不改。"""
        players = [{'hex_mayhem_score': {'score': v}} for v in (10, 20, 30, 40, 50)]
        titles = S.assign_team_titles(players, use_hex=True)
        before = dict(titles)
        filled, unfilled = S.fill_missing_titles(players, True, titles)
        self.assertEqual(titles, before, '正常路径不该被补位逻辑改动')
        self.assertEqual(filled, [])

    def test_unfilled_reported_when_table_exhausted(self):
        """称号表用尽时如实回报 unfilled，让调用方打日志而非静默。"""
        players = [{'hex_mayhem_score': {'score': v}} for v in range(10, 100, 10)]
        titles = {0: ('🦄', '千里马')}     # 占用最好的，剩 4 个空位
        filled, unfilled = S.fill_missing_titles(players, True, titles)
        # 9 人里下标 0 已有称号 → 8 人抢 4 个空位 = 补 4 个、剩 4 个
        self.assertEqual(len(filled), 4)
        self.assertEqual(len(unfilled), 4, '8 人只补 4 个，剩 4 个必须回报')


class TestSgpHelpers(unittest.TestCase):
    """SGP 层的纯函数（不发网络请求，可离线测）。"""

    def test_queue_tag(self):
        self.assertEqual(queue_id_to_tag(450), 'q_450')
        self.assertEqual(queue_id_to_tag(2400), 'q_2400')
        self.assertEqual(queue_id_to_tag(0), '')
        self.assertEqual(queue_id_to_tag(None), '')
        self.assertEqual(queue_id_to_tag('abc'), '')

    def test_puuid_deobfuscate_roundtrip(self):
        """异或掩码可逆：混淆 → 还原 应得回原值（这是匿名模式能查到战绩的前提）。"""
        from lcu.sgp import CHAMP_SELECT_PUUID_MASK
        real = 'a1b2c3d4-e5f6-7890-abcd-ef1234567890'
        raw = bytes.fromhex(real.replace('-', ''))
        enc = bytes(b ^ CHAMP_SELECT_PUUID_MASK[i] for i, b in enumerate(raw[:16]))
        h = enc.hex()
        obf = '-'.join((h[0:8], h[8:12], h[12:16], h[16:20], h[20:32]))
        self.assertEqual(deobfuscate_champ_select_puuid(obf), real)

    def test_puuid_deobfuscate_rejects_garbage(self):
        for bad in ('', 'not-a-uuid', None, 123, 'a1b2c3d4'):
            self.assertEqual(deobfuscate_champ_select_puuid(bad), '',
                             '非法输入必须返回空串, 不能把脏值送进查询接口')


class TestNoChatMessage(unittest.TestCase):
    """**产品约束（v5.3 修订）**：队友浮层默认只显示、不发聊天框。

    上游 sona 把五行文本 POST 到选人聊天会话（sendChampSelectMessage）；
    本项目默认渲染到独立浮层。**只有用户显式打开「自动发到聊天框」开关**才会
    经 lcu/api.py 的 `send_champ_select_message` 发送一条合并文本。

    这条差别必须由测试守住：
      ① 开关默认 False，且发送必须经过 post_chat 判据；
      ② 发送逻辑只许出现在 `_maybe_post_team_chat`（worker 内不得 POST）；
      ③ sgp.py 仍是纯读取数据源。

    ⚠️ 只禁「不受开关约束的发送」，不禁 GET /lol-chat/v1/me —— 那是**只读**地读
       当前区服 platformId（SGP 地址表要用），与"发消息"是两回事。
    """

    # 「发送聊天消息」的全部形态：方法名 / 会话消息端点
    SEND_FORMS = (
        'send_champ_select_message',
        'champ-select-message',
        '/conversations/{id}/messages',
        '/conversations/%s/messages',
    )

    def _scan(self, rel_path):
        path = os.path.join(_ROOT, rel_path)
        with open(path, encoding='utf-8') as f:
            return f.read()

    @staticmethod
    def _strip_comments(src):
        """剔除注释行，只留**会执行**的代码。"""
        import io
        import tokenize
        out = []
        try:
            for tok in tokenize.generate_tokens(io.StringIO(src).readline):
                if tok.type == tokenize.COMMENT:
                    continue
                out.append(tok.string)
        except Exception:
            return '\n'.join(l for l in src.splitlines()
                             if not l.lstrip().startswith('#'))
        return '\n'.join(out)

    def test_main_post_chat_is_gated(self):
        """发送必须集中在 _maybe_post_team_chat，且先判 post_chat 开关。"""
        src = self._scan('main.py')
        start = src.find('def _maybe_post_team_chat')
        self.assertGreater(start, 0, '找不到 _maybe_post_team_chat')
        end = src.find('def _clear_team_power', start)
        self.assertGreater(end, start)
        body = src[start:end]
        self.assertIn('post_chat', body, '发送前必须读 post_chat 开关')
        self.assertIn('if not post_chat', body, '开关关闭时必须直接返回')
        self.assertIn('send_champ_select_message', body,
                      '必须走 lcu/api.py 的唯一发送入口')
        # v5.3.1 卡死修复：发送必须丢后台线程，绝不能在主线程同步 POST。
        # 判据：_maybe_post_team_chat 体内不得直接出现 `self._api.` 同步调用，
        # 必须出现 `_detail_pool.submit`（把网络请求排进线程池）。
        self.assertIn('_detail_pool.submit', body,
                      '发送必须异步化（主线程同步 POST 会卡死 UI）')

    def test_clear_team_power_only_emits_signal(self):
        """v5.3.1 卡死修复：_clear_team_power 从 WS 后台线程被调用，
        必须只 emit 信号，绝不能直接碰浮层的 Qt 控件方法（hide/setText）。"""
        src = self._scan('main.py')
        start = src.find('def _clear_team_power')
        self.assertGreater(start, 0, '找不到 _clear_team_power')
        end = src.find('def _emit_ws_connected', start)
        self.assertGreater(end, start)
        body = src[start:end]
        self.assertIn('clear_rows()', body, '应调用浮层的跨线程安全入口 clear_rows')
        self.assertNotIn('.hide()', body, '不得直接调 Qt hide()（跨线程死锁）')
        self.assertNotIn('_team_float._do_', body, '不得直接调主线程槽')

    def test_worker_uses_mode_aware_queue_filter(self):
        """v5.3.2 战力不显示修复：海斗模式不得按当前 queueId 过滤战绩。

        根因：KIWI 自定义局（3270）不计入战绩库，按当前队列过滤必然查空 →
        「萌新上线」。海斗评分函数内部按 gameMode=='KIWI' 自筛，所以 KIWI
        模式必须传 queue_id=0（查全量近期对局）。
        """
        src = self._scan('main.py')
        start = src.find('def _team_power_worker')
        self.assertGreater(start, 0, '找不到 _team_power_worker')
        end = src.find('def _on_team_power_ready', start)
        self.assertGreater(end, start)
        body = src[start:end]
        self.assertIn('q_filter = 0 if is_hex else queue_id', body,
                      '海斗模式必须用 0（不过滤）查全量近期对局')

    def test_sgp_empty_with_queue_falls_back_to_native(self):
        """v5.3.2 修复：SGP 指定队列过滤后返回空列表，必须降级原生接口。"""
        src = self._scan(os.path.join('lcu', 'sgp.py'))
        start = src.find('def get_match_history')
        self.assertGreater(start, 0, '找不到 get_match_history')
        end = src.find('def _sgp_match_history', start)
        self.assertGreater(end, start)
        body = src[start:end]
        self.assertIn('_native_match_history', body)
        self.assertIn('not queue_id or got', body,
                      'SGP 空结果且带队列过滤时，必须降级原生接口')

    def test_main_worker_does_not_post(self):
        """worker 只算分，不得直接 POST —— 发送只能发生在 _maybe_post_team_chat。"""
        src = self._scan('main.py')
        start = src.find('def _team_power_worker')
        self.assertGreater(start, 0, '找不到 _team_power_worker')
        end = src.find('def _on_team_power_ready', start)
        self.assertGreater(end, start)
        body = src[start:end]
        self.assertNotIn('.post(', body, '_team_power_worker 里不该有 POST 调用')
        self.assertIn('get_match_history', body, '应通过 SGP 读战绩')

    def test_default_post_chat_is_off(self):
        src = self._scan(os.path.join('ui', 'main_window.py'))
        self.assertIn("'team_power_post_chat': False", src,
                      '自动发到聊天框默认必须为 False')

    def test_sgp_module_has_no_chat_send(self):
        src = self._strip_comments(self._scan(os.path.join('lcu', 'sgp.py')))
        for token in self.SEND_FORMS:
            self.assertNotIn(token, src,
                             f'lcu/sgp.py 里不该出现 {token}')

    def test_sgp_never_posts(self):
        """lcu/sgp.py 是**纯读取**数据源：不该有任何 POST/PATCH/DELETE。"""
        src = self._strip_comments(self._scan(os.path.join('lcu', 'sgp.py')))
        for method in ('.post(', '.patch(', '.delete('):
            self.assertNotIn(method, src,
                             f'lcu/sgp.py 里不该出现 {method}（它只读战绩，不写任何东西）')


class TestOverlayTeamPanel(unittest.TestCase):
    """独立浮层：行文本格式 + 小窗固定高度不再随队友面板变化。"""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_row_format(self):
        from ui.team_float import TeamFloatWindow
        line = TeamFloatWindow._format_row({
            'floor': 3, 'title': '🦄 千里马',
            'win_rate': 50.0, 'kda': 3.77, 'score_text': '3003',
        })
        self.assertIn('千里马', line)
        self.assertIn('50%', line)
        self.assertIn('3.77', line)
        self.assertIn('3003', line)

    def test_row_format_missing_values(self):
        """查不到战绩时整行退化成"无战绩"，而不是三处 -- 堆在一起。"""
        from ui.team_float import TeamFloatWindow
        line = TeamFloatWindow._format_row({'floor': 1, 'title': '🆕 萌新上线'})
        self.assertIn('无战绩', line, '查不到数据应明确说"无战绩"')

    def test_row_format_partial_missing(self):
        """只有一项缺失时只把那一项显示成 --。"""
        from ui.team_float import TeamFloatWindow
        line = TeamFloatWindow._format_row(
            {'floor': 2, 'title': '🐎 中等马', 'win_rate': 50.0,
             'kda': None, 'score_text': '2500'})
        self.assertIn('50%', line)
        self.assertIn('KDA--', line)
        self.assertIn('2500', line)

    def test_overlay_height_stays_fixed(self):
        """队友数据不再拉长小窗：OverlayWindow 恒为 300×420。"""
        from ui.overlay_window import OverlayWindow, OVERLAY_BASE_H
        ov = OverlayWindow()
        try:
            self.assertEqual(ov.width(), 300)
            self.assertEqual(ov.height(), OVERLAY_BASE_H,
                             '小窗高度必须恒为 420，不再随队友面板加高')
            self.assertFalse(hasattr(ov, '_team_panel'),
                             '内嵌 TeamPowerPanel 应已移除')
        finally:
            ov.close()

    def test_float_row_labels_hidden_initially(self):
        """浮层初始不显示、5 行标签就位。"""
        from ui.team_float import TeamFloatWindow
        fw = TeamFloatWindow()
        try:
            self.assertFalse(fw.isVisible(), '初始应隐藏')
            self.assertEqual(len(fw._row_labels), 5)
        finally:
            fw.close()

    def test_clear_rows_is_cross_thread_safe(self):
        """v5.3.1 卡死修复：clear_rows / set_rows 必须只 emit 信号，
        绝不能直接调用 self.hide() 或 self._do_clear_rows()。"""
        import inspect
        from ui.team_float import TeamFloatWindow
        for name in ('set_rows', 'clear_rows'):
            src = inspect.getsource(getattr(TeamFloatWindow, name))
            self.assertIn('emit', src, f'{name} 必须只发信号（跨线程安全）')
            self.assertNotIn('self.hide()', src,
                             f'{name} 不得直接调 hide()（WS 线程调用会死锁）')
            self.assertNotIn('_do_clear_rows()', src,
                             f'{name} 不得直接调主线程槽')

    def test_position_is_pure_ratio_no_detection(self):
        """v5.4 架构：位置必须**只由固定比例决定**，与抓帧检测结果无关。

        这是「时好时坏」的根治方案 —— 玩家列表位置恒定，任何依赖图像检测的
        动态推断都会引入误差（暗色头像漏检、头像异步加载、高亮动画）。
        护栏：同一窗口尺寸下，反复调用定位，y 必须完全相同。
        """
        from ui.team_float import TeamFloatWindow
        fw = TeamFloatWindow()
        try:
            fw._anchor_rect = (101, 11, 1381, 731)   # 1280×720
            fw._rows_data = [
                {'floor': i + 1, 'title': '🐎 中等马', 'win_rate': 50.0,
                 'kda': 4.0, 'score_text': '2200', 'is_me': False,
                 'win_label': '海斗胜率', 'score_label': '海斗战力'}
                for i in range(5)
            ]
            ys = []
            for _ in range(10):
                fw._place_and_paint()
                ys.append(fw.geometry().y())
            self.assertEqual(len(set(ys)), 1,
                             f'纯比例定位必须恒定，实得 {sorted(set(ys))}')
        finally:
            fw.close()

    def test_row_centers_match_calibration(self):
        """比例值必须与真实截图标定一致（1280×720 实测**头像框中心**）。

        v5.4 重标：早期误用「名字文字行」标定（125.3/446.2 → 中心 0.3969H），
        比头像真实中心高 8px，导致浮层整体偏上。改用头像框中心后：
          c49f(5人): 134.5/215.5/295.0/372.5/454.0
          60fd(5人): 133.5/212.5/295.5/378.0/452.5
          ff4d(单人): 294.5
        容差 ±6px（UI 等比缩放 + 取整 + 各图卡片高度差异）。
        """
        from ui.team_float import TeamFloatWindow
        first, step = TeamFloatWindow._row_centers(1280, 720, 5)
        got = [first + i * step for i in range(5)]
        # 两张图逐行取平均作期望
        expect = [(134.5 + 133.5) / 2, (215.5 + 212.5) / 2, (295.0 + 295.5) / 2,
                  (372.5 + 378.0) / 2, (454.0 + 452.5) / 2]
        for i, (g, e) in enumerate(zip(got, expect)):
            self.assertLessEqual(abs(g - e), 6.0,
                                 f'第 {i+1} 行中心 {g:.1f} 与标定 {e:.1f} 偏差过大')

    def test_single_row_is_vertically_centered(self):
        """单人自定义只有自己一行 → 必须落在实测中心 294.5（用户确认「中间位置」）。"""
        from ui.team_float import TeamFloatWindow
        first, _step = TeamFloatWindow._row_centers(1280, 720, 1)
        self.assertLessEqual(abs(first - 294.5), 3.0,
                             f'单行必须落在实测中心 ≈294.5，实得 {first:.1f}')

    def test_float_clamped_inside_client_window(self):
        """v5.4：浮层上下缘不得越出客户端窗口。"""
        from ui.team_float import TeamFloatWindow
        fw = TeamFloatWindow()
        try:
            fw.setWindowFlags(fw.windowFlags() | 0x00000800)
            top, bottom = 100, 820
            fw._anchor_rect = (101, top, 1381, bottom)
            fw._rows_data = [
                {'floor': i + 1, 'title': '🐎 中等马', 'win_rate': 50.0,
                 'kda': 4.0, 'score_text': '2200', 'is_me': False,
                 'win_label': '海斗胜率', 'score_label': '海斗战力'}
                for i in range(5)
            ]
            fw._place_and_paint_for_grab()
            g = fw.geometry()
            self.assertLessEqual(g.y() + g.height(), bottom,
                                 '浮层下缘不得越出客户端窗口底部')
            self.assertGreaterEqual(g.y(), top, '浮层上缘不得越出客户端窗口顶部')
        finally:
            fw.close()

    def test_row_count_follows_data(self):
        """行数必须由**数据**决定，5 行数据画满 5 行、顺序与数据一致。"""
        from ui.team_float import TeamFloatWindow
        fw = TeamFloatWindow()
        try:
            fw.setWindowFlags(fw.windowFlags() | 0x00000800)
            fw._anchor_rect = (101, 11, 1381, 731)
            fw._rows_data = [
                {'floor': i + 1, 'title': t, 'win_rate': 50.0, 'kda': 4.0,
                 'score_text': '2200', 'is_me': False,
                 'win_label': '海斗胜率', 'score_label': '海斗战力'}
                for i, t in enumerate(['🐴 下等马', '🐎 中等马', '🦄 千里马',
                                       '🏇 上等马', '🐂 纯牛马'])
            ]
            fw._place_and_paint_for_grab()
            texts = [lbl.text() for lbl in fw._row_labels]
            non_empty = [t for t in texts if t]
            self.assertEqual(len(non_empty), 5, '5 行数据必须画满 5 行')
            self.assertIn('下等马', texts[0], '第 1 行必须是数据第 1 行')
            self.assertIn('纯牛马', texts[4], '第 5 行必须是数据第 5 行')
            # 5 行高度 = 4×80.2(真实行距) + 56(行高) + 12(留白) ≈ 389
            self.assertGreater(fw.height(), 370, '5 行浮层高度应 > 370px')
            self.assertLess(fw.height(), 420, '5 行浮层高度不应超过 420px')
        finally:
            fw.close()


class TestMainWiring(unittest.TestCase):
    """接线检查：开关关掉时不该触发查询（避免用户没开就偷偷打 SGP）。"""

    def test_toggle_off_skips(self):
        src = open(os.path.join(_ROOT, 'main.py'), encoding='utf-8').read()
        start = src.find('def _maybe_refresh_team_power')
        self.assertGreater(start, 0)
        end = src.find('def _team_power_worker', start)
        body = src[start:end]
        self.assertIn("if not enabled", body, '开关关闭时必须提前返回')
        self.assertIn('_team_power_inflight', body, '必须有在途去重')

    def test_default_is_off(self):
        """默认关 —— 没要求就不该默认消耗流量/给客户端加负载。"""
        src = open(os.path.join(_ROOT, 'ui', 'main_window.py'), encoding='utf-8').read()
        self.assertIn("'team_power_panel': False", src,
                      'team_power_panel 默认值必须为 False')


class TestInflightDedup(unittest.TestCase):
    """**行为测试**：并发调用 _maybe_refresh_team_power 只能提交一次任务。

    为什么必须测行为而不能只查源码：上一版只断言源码里有 `_team_power_inflight`
    这个字符串，而把 check-then-set 改成裸 `self._team_power_inflight = True`
    （去掉"已在途就 return"）之后**字符串还在、测试仍绿** —— 护栏没牙。
    这里用真实的 AppController._maybe_refresh_team_power（未绑定方法 + 轻量宿主），
    数线程池 submit 被调了几次。
    """

    class _Host:
        """只提供 _maybe_refresh_team_power 需要的属性，避开 AppController 的重量级构造。"""
        def __init__(self, enabled=True, float_win=True):
            import threading
            self._team_power_lock = threading.Lock()
            self._team_power_inflight = False
            self._enabled = enabled
            self._team_float = object() if float_win else None
            self.submitted = 0
            self._detail_pool = self._make_pool()

        def _make_pool(self):
            host = self

            class _Pool:
                def submit(self, fn, *a, **kw):
                    host.submitted += 1
                    return None
            return _Pool()

        def _team_power_setting(self):
            return self._enabled, False, 20

        def _team_power_worker(self):
            """worker 本体不在这里跑（行为测试只数 submit 次数）。"""
            return None

    def setUp(self):
        import types
        # 直接从 main.py 取真实实现（不 import main，避免它连带拉起 Qt 全链）
        src_path = os.path.join(_ROOT, 'main.py')
        with open(src_path, encoding='utf-8') as f:
            self._src = f.read()
        ns = {}
        # 抽出单个方法体编译成独立函数，绑到 _Host 上 —— 测的就是线上那份代码
        start = self._src.find('    def _maybe_refresh_team_power')
        end = self._src.find('    def _team_power_worker', start)
        self.assertGreater(start, 0, '找不到 _maybe_refresh_team_power')
        self.assertGreater(end, start, '找不到 _team_power_worker')
        body = self._src[start:end]
        # 从 def 行起保留缩进（类内方法体），补一层的 wrapper 供 exec
        wrapper = 'class _M:\n' + body
        exec(compile(wrapper, '<extract>', 'exec'), ns)
        self._fn = ns['_M']._maybe_refresh_team_power
        self._types = types

    def _call(self, host):
        return self._types.MethodType(self._fn, host)()

    def test_concurrent_calls_submit_once(self):
        """第二次调用（第一次仍在途）不得重复提交。"""
        host = self._Host()
        self._call(host)
        self.assertEqual(host.submitted, 1, '首次调用应提交一次')
        self.assertTrue(host._team_power_inflight, '首次后应置在途')
        # 模拟 worker 还没回来时的重复触发（_on_bench 每秒一次就是这个场景）
        self._call(host)
        self._call(host)
        self.assertEqual(host.submitted, 1,
                         '在途期间重复触发不得再提交（去掉 return 就会变成 3）')

    def test_after_worker_done_can_submit_again(self):
        """worker 完成后（inflight 复位）应能再次提交。"""
        host = self._Host()
        self._call(host)
        host._team_power_inflight = False
        self._call(host)
        self.assertEqual(host.submitted, 2)

    def test_disabled_never_submits(self):
        host = self._Host(enabled=False)
        self._call(host)
        self.assertEqual(host.submitted, 0, '开关关闭时一次都不该提交')

    def test_no_float_never_submits(self):
        host = self._Host(float_win=False)
        self._call(host)
        self.assertEqual(host.submitted, 0, '没有浮层时不该提交')


class TestWorkerSkipDoesNotClearPanel(unittest.TestCase):
    """**行为测试**：worker 在"同一批队友已算过"时必须静默跳过，
    绝不能把空 rows emit 出去（否则面板每秒被清空一次，表现为"闪一下就没了"）。

    这是实现时真实踩到的缺陷：原来用 `return` 跳过后，末尾的
    `emit(rows, hint)` 仍会执行并推一个空列表。字符串断言抓不到这种控制流问题，
    所以这里把 worker 方法体整段抽出来真跑一遍，数 emit 次数。
    """

    def _load_worker(self):
        """从 main.py 抽取 _team_power_worker + _TeamPowerSkip，编译成可调用的类。"""
        with open(os.path.join(_ROOT, 'main.py'), encoding='utf-8') as f:
            src = f.read()
        skip_start = src.find('class _TeamPowerSkip')
        self.assertGreater(skip_start, 0, '找不到 _TeamPowerSkip 哨兵类')
        skip_end = src.find('class AppController', skip_start)
        skip_cls = src[skip_start:skip_end]

        start = src.find('    def _team_power_worker')
        self.assertGreater(start, 0)
        end = src.find('    @ui_slot\n    def _on_team_power_ready', start)
        self.assertGreater(end, start)
        worker = src[start:end]

        ns = {'threading': __import__('threading'), '_strength': S}
        exec(compile(skip_cls, '<skip>', 'exec'), ns)
        exec(compile('class _M:\n' + worker, '<worker>', 'exec'), ns)
        return ns['_M']._team_power_worker, ns['_TeamPowerSkip']

    def _host(self, players, enabled=True):
        import threading

        host_cls = type('Host', (object,), {})
        host = host_cls()
        host._team_power_lock = threading.Lock()
        host._team_power_inflight = True
        host._team_power_sig_key = ''
        host.emits = []
        host.fetch_count = 0
        host._enabled = enabled
        host._team = {'queue_id': 450, 'game_mode': 'ARAM',
                      'my_cell': 0, 'players': players}

        class _Sig:
            def __init__(self, h):
                self.h = h

            def emit(self, rows, hint, sig=''):
                self.h.emits.append((list(rows), hint, sig))

        host._team_power_sig = _Sig(host)

        class _Sgp:
            def __init__(self, h):
                self.h = h

            def get_champ_select_team(self):
                return self.h._team

            def get_match_history(self, puuid, count=20, queue_id=None):
                self.h.fetch_count += 1
                return []

        host._sgp = _Sgp(host)
        host._team_power_setting = lambda: (host._enabled, False, 20)
        return host

    def test_second_call_with_same_team_does_not_emit(self):
        fn, _skip = self._load_worker()
        players = [{'puuid': 'p%d' % i, 'floor': i + 1, 'is_me': i == 0}
                   for i in range(3)]
        host = self._host(players)
        fn(host)                       # 第一次：算一遍并 emit
        self.assertEqual(len(host.emits), 1, '第一次应 emit 一次')
        self.assertEqual(host.fetch_count, 3, '应拉 3 个人的战绩')

        fn(host)                       # 第二次：同一批队友 → 静默跳过
        self.assertEqual(len(host.emits), 1,
                         '同一批队友再触发不得 emit（否则空结果会清空面板）')
        self.assertEqual(host.fetch_count, 3, '不得重复拉战绩')

    def test_change_floor_order_does_not_refetch(self):
        """换楼（顺序变了、人没变）不该重新拉战绩。"""
        fn, _skip = self._load_worker()
        players = [{'puuid': 'p0', 'floor': 1}, {'puuid': 'p1', 'floor': 2}]
        host = self._host(players)
        fn(host)
        self.assertEqual(host.fetch_count, 2)
        # 换成相反顺序（换楼），puuid 集合不变
        host._team['players'] = [{'puuid': 'p1', 'floor': 1},
                                 {'puuid': 'p0', 'floor': 2}]
        fn(host)
        self.assertEqual(host.fetch_count, 2, '换楼不该重拉（sig 应按 puuid 排序）')
        self.assertEqual(len(host.emits), 1)

    def test_new_team_refetches(self):
        fn, _skip = self._load_worker()
        host = self._host([{'puuid': 'p0', 'floor': 1}])
        fn(host)
        host._team['players'] = [{'puuid': 'x9', 'floor': 1}]
        fn(host)
        self.assertEqual(host.fetch_count, 2, '换了人应重新拉')

    def test_disabled_emits_empty_to_clear(self):
        """开关被关掉 → 应 emit 空列表（清面板），而不是静默跳过。"""
        fn, _skip = self._load_worker()
        host = self._host([{'puuid': 'p0', 'floor': 1}], enabled=False)
        fn(host)
        self.assertEqual(len(host.emits), 1, '关闭开关应清屏')
        self.assertEqual(host.emits[0][0], [], '清屏应发空 rows')


class TestLiveFindings(unittest.TestCase):
    """真机验证（2026-12-02, queueId=2400）暴露的三个缺陷的护栏。

    这三条都是**跑真实数据才发现**的，纯构造夹具+论文式推理抓不到：
      ① 海克斯大乱斗 gameMode = 'KIWI'，而上游只判 'ARAM' → 落到 UNKNOWN，
         用标准模式基线（cs 6.2 / 视野 0.75）评价大乱斗 → vision 0.2 / farming 14.9
      ② calculate_hex_mayhem_game_score 不返回 kda → 海斗模式 KDA 永远显示 '--'
      ③ 大乱斗全场没人买眼，vision 恒 0 却仍占 8% 权重 → 给所有人白扣分
    """

    def test_kiwi_maps_to_aram_baseline(self):
        """KIWI 必须走 ARAM 基线，不能落到 UNKNOWN。"""
        self.assertEqual(S.infer_role({'json': {'gameMode': 'KIWI'}}, {}), 'ARAM')
        self.assertEqual(S.infer_role({'json': {'gameMode': 'ARAM'}}, {}), 'ARAM')
        # 标准模式仍按位置判
        self.assertEqual(
            S.infer_role({'json': {'gameMode': 'CLASSIC'}},
                         {'teamPosition': 'MIDDLE'}), 'MIDDLE')

    def test_kiwi_farming_not_punished(self):
        """同一份补刀数据，KIWI 局的 farming 分必须高于按标准模式判的结果。

        这是"大乱斗用 ARAM 基线"的可观测意义：2 cs/min 在大乱斗里不算差，
        在标准模式里就是极差。直接对比两种 mode 下的同一份数据，比硬编码
        一个阈值更能表达意图（阈值会随调参漂移，差值关系不会）。
        """
        def farming_of(mode):
            p = [_participant('p0', 100, totalMinionsKilled=80,
                              neutralMinionsKilled=0, timePlayed=1200)] + \
                [_participant('p%d' % i, 100, totalMinionsKilled=80,
                              timePlayed=1200) for i in range(1, 5)]
            game = _game(p, mode=mode, duration=1200)
            got = S.calculate_game_strength_score(game, 'p0')
            self.assertIsNotNone(got)
            return got['role'], got['breakdown']['farming']

        role_kiwi, farm_kiwi = farming_of('KIWI')
        role_classic, farm_classic = farming_of('CLASSIC')
        self.assertEqual(role_kiwi, 'ARAM', 'KIWI 必须走 ARAM 基线')
        self.assertEqual(role_classic, 'UNKNOWN', '标准模式无位置信息时是 UNKNOWN')
        self.assertGreater(farm_kiwi, farm_classic + 10.0,
                           '大乱斗基线应显著宽于标准模式基线（4.0 vs 6.2 cs/min）')

    def test_hex_game_score_exposes_kda(self):
        """海斗单局必须带出 kda —— 否则面板里 KDA 永远 '--'。"""
        games = [_game(game_id=i, mode='KIWI', duration=900) for i in range(3)]
        hs = S.calculate_hex_mayhem_score(games, 'p0')
        self.assertIsNotNone(hs)
        for g in hs['games']:
            self.assertIn('kda', g, '海斗单局必须返回 kda 字段')
            self.assertIsInstance(g['kda'], (int, float))
            self.assertGreater(g['kda'], 0)
        # 汇总侧也要能提取出来（worker 就是从这里取的）
        kdas = [g.get('kda') for g in hs['games']
                if isinstance(g.get('kda'), (int, float))]
        self.assertEqual(len(kdas), len(hs['games']),
                         '所有海斗局都该能提取 kda')

    def test_aram_drops_vision_weight(self):
        """大乱斗里 vision 恒 0，不该靠它拉低整体分。

        做法是**把权重分给其它维度**，不是归零 —— 归零会让权重和 < 1，
        所有人分数被系统性压低。
        """
        # 两个玩家其它指标完全一样，只有视野天差地别
        p = [
            _participant('good', 100, visionScore=200, wardsPlaced=50),
            _participant('bad', 100, visionScore=0, wardsPlaced=0),
        ] + [_participant('p%d' % i, 100, visionScore=0, wardsPlaced=0)
             for i in range(2)] + \
            [_participant('e%d' % i, 200, win=False) for i in range(4)]
        game = _game(p, mode='KIWI', duration=900)
        a = S.calculate_game_strength_score(game, 'good')
        b = S.calculate_game_strength_score(game, 'bad')
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        # 视野差 200 在剔除 vision 权重后应当**完全不影响**综合分。
        # 阈值必须收紧到 0.05：实测"保留 vision"时两者差 1.09、"剔除"时差 0.00，
        # 用一个宽松阈值（如 1.5）两种实现都能过，护栏等于没牙。
        self.assertLess(abs(a['score'] - b['score']), 0.05,
                        '大乱斗里视野差距不该影响综合分（该维度权重应被剔除）')

    def test_vision_weight_redistributed_not_zeroed(self):
        """剔除 vision 后**总权重和仍为 1** —— 不是把权重归零。

        为什么这条要真的走评分函数：归零的话权重和变成 0.92，所有人的分数都被
        系统性压低 8%，但每人降幅一样、名次也不变 —— 光看相对分发现不了，
        必须从"绝对分是否被整体压低"这个角度测。

        构造一个**所有维度都拿满分**的局（各项都远超目标、赢、不死、高伤高补刀），
        若权重和为 1，展示分应顶到上限附近；若 vision 权重被归零，则顶不到。
        """
        perfect = dict(
            kills=40, deaths=0, assists=50, win=True,
            totalDamageDealtToChampions=200000, totalDamageTaken=200000,
            goldEarned=80000, damageDealtToObjectives=60000,
            totalMinionsKilled=600, neutralMinionsKilled=0,
            visionScore=500, wardsPlaced=80, wardsKilled=40,
            detectorWardsPlaced=20, damageSelfMitigated=100000,
            totalHeal=50000, totalHealsOnTeammates=30000,
            totalDamageShieldedOnTeammates=30000,
            damageDealtToTurrets=40000, timePlayed=1800,
            challenges={'hadAfkTeammate': 0},
        )
        p = [_participant('p0', 100, **perfect)] + \
            [_participant('p%d' % i, 100) for i in range(1, 5)] + \
            [_participant('e%d' % i, 200, win=False) for i in range(5)]
        game = _game(p, mode='ARAM', duration=1800)
        got = S.calculate_game_strength_score(game, 'p0')
        self.assertIsNotNone(got)
        self.assertEqual(got['role'], 'ARAM')
        # 直接看展示分：满分表现应 ≥ 15.0（16 分制里属"天籁主宰"档）
        self.assertGreaterEqual(
            got['score'], 15.0,
            '大乱斗满分表现应顶到展示分上限附近；若 vision 权重被归零，'
            '权重和只有 0.92，分数会被系统性压低而顶不到这一档')


class TestTokenRefreshAndFallback(unittest.TestCase):
    """真机第二轮验证（2026-12-02 22:52 截图）暴露的三个缺陷。

    截图现象：5 行全是「萌新上线 无战绩」，日志里连着 5 行 `[SGP] 请求失败 401`。
    三个独立缺陷叠在一起，才让"鉴权失败"看起来像"这些人真没战绩"：
      ① accessToken 是约 10 分钟寿命的短命 JWT，却只在 self._entitlements
         为 None 时取一次 → 应用跑十几分钟后永久 401
      ② LCU 原生降级返回**扁平结构**，而上层读 `game['json']` →
         calculate_* 恒 None（明明拿得到 21 局数据却算不出分）
      ③ 401 与"真的没打过"都渲染成「无战绩」→ 故障被静默
    """

    def test_token_force_refresh_on_401(self):
        """401 必须强制刷新 token 并重试，而不是直接放弃。"""
        from lcu.sgp import SgpClient

        calls = {'ent': [], 'http': 0}

        class _Api:
            def get(self, ep):
                if ep == '/entitlements/v1/token':
                    calls['ent'].append(ep)
                    return {'accessToken': 'tok%d' % len(calls['ent']),
                            'issuer': 'http://tj101-bcs-internal.lol.qq.com:28088'}
                if ep == '/lol-chat/v1/me':
                    return {'platformId': 'TJ101'}
                return None

        class _Resp:
            def __init__(self, code):
                self.status_code = code
                self.text = '{"status":{"status_code":401}}'

            def json(self):
                return {'games': [{'json': {}}]}

        class _Http:
            def get(self, url, headers=None, timeout=None):
                calls['http'] += 1
                # 第一次 401（模拟 token 过期），第二次 200
                return _Resp(401 if calls['http'] == 1 else 200)

        cli = SgpClient(_Api())
        cli._http = _Http()
        got = cli.get_match_history('p0', count=2, queue_id=450)
        self.assertEqual(len(calls['ent']), 2,
                         '401 后必须重新取 token（原实现只取一次，永久 401）')
        self.assertEqual(calls['http'], 2, '应重试一次')
        self.assertTrue(got, '重试成功后应拿到数据')

    def test_native_fallback_maps_to_sgp_shape(self):
        """LCU 原生降级必须转成 SGP 结构，否则评分恒 None。"""
        from lcu.sgp import SgpClient

        native_game = {
            'gameId': 401215294104, 'gameMode': 'KIWI', 'queueId': 2400,
            'gameDuration': 1179, 'gameCreation': 1796200000000,
            'platformId': 'TJ101',
            'participantIdentities': [
                {'participantId': 1,
                 'player': {'puuid': 'me-puuid', 'gameName': '测试'}},
            ],
            'participants': [
                {'participantId': 1, 'teamId': 100, 'championId': 103,
                 'timeline': {'lane': 'MIDDLE'},
                 'stats': {'kills': 10, 'deaths': 2, 'assists': 20, 'win': True,
                           'goldEarned': 15000,
                           'totalDamageDealtToChampions': 30000,
                           'totalDamageTaken': 20000,
                           'totalMinionsKilled': 150,
                           'visionScore': 30, 'wardsPlaced': 10,
                           'wardsKilled': 3, 'damageSelfMitigated': 9000,
                           'totalHeal': 3000,
                           'damageDealtToObjectives': 8000,
                           'damageDealtToTurrets': 4000}},
            ],
        }
        mapped = SgpClient._map_native_game_to_sgp(native_game)
        # 结构必须是 SGP 的嵌套形状
        self.assertIn('json', mapped)
        self.assertEqual(mapped['json']['gameId'], 401215294104)
        self.assertEqual(mapped['json']['gameMode'], 'KIWI')
        parts = mapped['json']['participants']
        self.assertEqual(len(parts), 1)
        p = parts[0]
        self.assertEqual(p['puuid'], 'me-puuid', '要能从 identities 关联出 puuid')
        self.assertEqual(p['kills'], 10, 'stats 里的数值要摊平到 participant 上')
        self.assertIn('challenges', p, '缺 challenges 时也要补空 dict')

        # 转换后的结构必须真的能被评分函数吃进去
        got = S.calculate_game_strength_score(mapped, 'me-puuid')
        self.assertIsNotNone(got,
                             '转换后若仍算不出分，说明降级路径依旧无效')
        self.assertEqual(got['role'], 'ARAM', 'KIWI 应走 ARAM 基线')

    def test_native_history_end_to_end(self):
        """完整走一遍 _native_match_history（含 queueId 本地过滤）。"""
        from lcu.sgp import SgpClient

        class _Api:
            def get_recent_matches(self, puuid, count=10):
                return {'games': {'games': [
                    {'gameId': 1, 'gameMode': 'KIWI', 'queueId': 2400,
                     'gameDuration': 900, 'platformId': 'TJ101',
                     'participantIdentities': [
                         {'participantId': 1, 'player': {'puuid': 'p0'}}],
                     'participants': [
                         {'participantId': 1, 'teamId': 100, 'championId': 1,
                          'stats': {'kills': 5, 'deaths': 3, 'assists': 8,
                                    'win': True}}]},
                    {'gameId': 2, 'gameMode': 'CLASSIC', 'queueId': 420,
                     'gameDuration': 1800, 'platformId': 'TJ101',
                     'participantIdentities': [
                         {'participantId': 1, 'player': {'puuid': 'p0'}}],
                     'participants': [
                         {'participantId': 1, 'teamId': 100, 'championId': 1,
                          'stats': {'kills': 1, 'deaths': 9, 'assists': 0,
                                    'win': False}}]},
                ]}}

        cli = SgpClient(_Api())
        got = cli._native_match_history('p0', count=20, queue_id=2400,
                                        start_index=0)
        self.assertEqual(len(got), 1, 'queueId=2400 应只留下 KIWI 那一局')
        self.assertIn('json', got[0], '返回的必须是 SGP 结构')
        self.assertEqual(got[0]['json']['gameMode'], 'KIWI')

    def test_native_cannot_produce_hex_score(self):
        """原生降级算不出海斗分 —— 这是数据源限制，必须被显式承认。

        国服 LCU 列表端点对每局只回查询者本人那一条 participant
        （真机实测 participants=1），而海斗分需要同局 ≥6 人做 z 分标准化。
        这里钉住"确实算不出"，避免以后有人误以为修好了、或把它当成
        "该玩家没有海斗战绩"。
        """
        from lcu.sgp import SgpClient

        native = {
            'gameId': 1, 'gameMode': 'KIWI', 'queueId': 2400,
            'gameDuration': 900, 'platformId': 'TJ101',
            'participantIdentities': [
                {'participantId': 1, 'player': {'puuid': 'p0'}}],
            'participants': [
                {'participantId': 1, 'teamId': 100, 'championId': 1,
                 'stats': {'kills': 5, 'deaths': 3, 'assists': 8, 'win': True}}],
        }
        mapped = SgpClient._map_native_game_to_sgp(native)
        self.assertEqual(len(mapped['json']['participants']), 1)
        # 综合评分可以算（单人纵向对比）
        self.assertIsNotNone(S.calculate_game_strength_score(mapped, 'p0'))
        # 海斗分算不出（需要同局多人）
        self.assertIsNone(S.calculate_hex_mayhem_score([mapped], 'p0'),
                          '原生单 participant 数据不足以做同局 z 分标准化')


class TestFetchStateDistinction(unittest.TestCase):
    """「查询失败」不能显示成「无战绩」—— 那会把鉴权故障伪装成正常空结果。"""

    def test_failed_vs_empty_render_differently(self):
        from ui.team_float import TeamFloatWindow
        empty_line = TeamFloatWindow._format_row(
            {'floor': 1, 'title': '🆕 萌新上线', 'fetch': 'empty'})
        failed_line = TeamFloatWindow._format_row(
            {'floor': 1, 'title': '🆕 萌新上线', 'fetch': 'failed'})
        self.assertIn('无战绩', empty_line)
        self.assertIn('查询失败', failed_line)
        self.assertNotEqual(empty_line, failed_line,
                            '查不到和查失败必须能区分，否则故障无从发现')

    def test_fetch_state_computed_in_worker(self):
        """worker 必须按"有没有拿到原始对局"区分 empty / failed。"""
        src = open(os.path.join(_ROOT, 'main.py'), encoding='utf-8').read()
        start = src.find('def _team_power_worker')
        end = src.find('def _on_team_power_ready', start)
        body = src[start:end]
        self.assertIn("'fetch': 'ok' if games else 'empty'", body)
        self.assertIn("stats['fetch'] = 'failed'", body,
                      '有原始数据却算不出分时也要标成 failed')


class TestTokenLifecycle(unittest.TestCase):
    """token 管理三层策略（对齐 LeagueAkari 的 _syncLcuEntitlements）。

    ① 首次按需拉取   ② WS 推送覆盖   ③ 断线清缓存   ④ 主动提前刷新

    背景（2026-12-02 国服 TJ101 实测，13 分钟 WS 监听）：
      上游 sona 注释称「LCU 会在 token 即将过期时主动推送」——**国服不成立**。
      实测只收到 1 次推送，发生在 token 签发那一刻（推送 23:27:38 / iat 23:27:37），
      之后 token 静默轮换、不再推送。所以 ② 无法保活，必须靠 ④。
    """

    @staticmethod
    def _jwt(exp, alg='none'):
        import base64
        import json as _json
        h = base64.urlsafe_b64encode(
            _json.dumps({'alg': alg}).encode()).rstrip(b'=').decode()
        p = base64.urlsafe_b64encode(
            _json.dumps({'exp': exp}).encode()).rstrip(b'=').decode()
        return '%s.%s.sig' % (h, p)

    def _client(self):
        from lcu.sgp import SgpClient
        return SgpClient(_FakeApi())

    # ---------- ④ exp 解析 ----------

    def test_parse_jwt_exp_normal(self):
        from lcu.sgp import SgpClient
        self.assertEqual(SgpClient.parse_jwt_exp(self._jwt(1796225857)),
                         1796225857.0)

    def test_parse_jwt_exp_rejects_garbage(self):
        from lcu.sgp import SgpClient
        for bad in ('', 'abc', 'a.b', None, 123, 'x.y.z', 'a.b.c.d',
                    'not.a.jwt'):
            self.assertEqual(SgpClient.parse_jwt_exp(bad), 0.0,
                             '解析失败必须返回 0（当作"不知道"，交给 401 兜底）')

    # ---------- ④ 主动刷新 ----------

    def test_refresh_when_token_near_expiry(self):
        """距过期不足余量时必须主动换新 —— 国服唯一可靠的保活手段。"""
        import time
        from lcu.sgp import EXPIRY_MARGIN_S
        cli = self._client()
        cli._store_entitlements({'accessToken': self._jwt(
            int(time.time()) + EXPIRY_MARGIN_S - 10)})
        before = cli._api.calls
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, before + 1,
                         'token 快过期了必须主动重取')

    def test_no_refresh_when_token_fresh(self):
        import time
        cli = self._client()
        cli._store_entitlements({'accessToken': self._jwt(
            int(time.time()) + 600)})
        before = cli._api.calls
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, before,
                         'token 还够用就不该折腾（每次查询都重取会拖慢 5 人查询）')

    def test_refresh_when_token_expired(self):
        import time
        cli = self._client()
        cli._store_entitlements({'accessToken': self._jwt(
            int(time.time()) - 100)})
        before = cli._api.calls
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, before + 1)

    def test_no_proactive_refresh_for_opaque_token(self):
        """解析不出 exp 的 token 不主动刷（只能靠 401 兜底）。

        否则每轮查询都会白打一次 REST —— 而 opaque token 可能完全有效。
        """
        cli = self._client()
        cli._store_entitlements({'accessToken': 'opaque.non.jwt'})
        before = cli._api.calls
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, before)

    # ---------- ④a 冷却：换了还是同一个 ----------

    def test_same_token_returned_enters_cooldown(self):
        """LCU 在轮换前会返回**同一个**快过期 token —— 不能每轮都重取。

        真机实测（2026-12-02）：token 只剩 54 秒时调 /entitlements/v1/token，
        拿回来的还是那一个（LCU 尚未签发新值）。没有冷却的话，
        一次 5 人查询会白打 5 次 token 端点，而且每次都拿到旧值。
        """
        import time
        cli = self._client()
        stale = self._jwt(int(time.time()) + 5)     # 只剩 5 秒，低于阈值
        calls = {'n': 0}

        def fake_get(ep):
            if ep == '/entitlements/v1/token':
                calls['n'] += 1
                return {'accessToken': stale, 'issuer': 'x'}   # 每次都同一个
            return None

        cli._api.get = fake_get

        cli._store_entitlements({'accessToken': stale})
        cli._refresh_if_expiring()          # 第一次：重取（但拿回同一个）
        self.assertEqual(calls['n'], 1, '第一次应尝试重取')

        cli._refresh_if_expiring()          # 第二次：应命中冷却，不再重取
        self.assertEqual(calls['n'], 1,
                         '拿回同一个 token 后应进入冷却，不得每轮白打请求')

    def test_cooldown_expires_and_retries(self):
        """冷却期过后应允许再试（否则真的换了也永远不重试）。"""
        import time
        from lcu.sgp import REFRESH_COOLDOWN_S
        cli = self._client()
        stale = self._jwt(int(time.time()) + 5)
        calls = {'n': 0}

        def fake_get(ep):
            if ep == '/entitlements/v1/token':
                calls['n'] += 1
                return {'accessToken': stale, 'issuer': 'x'}
            return None

        cli._api.get = fake_get
        cli._store_entitlements({'accessToken': stale})
        cli._refresh_if_expiring()
        first = calls['n']
        # 手动把上次刷新时间往前拨，模拟冷却已过
        cli._last_refresh_at = time.time() - REFRESH_COOLDOWN_S - 1
        cli._refresh_if_expiring()
        self.assertEqual(calls['n'], first + 1, '冷却过后应重新尝试')

    def test_new_token_after_refresh_resets_cooldown_state(self):
        """真换到新 token 时不该进冷却（否则后续又会白等）。"""
        import time
        cli = self._client()
        cli._store_entitlements({'accessToken': self._jwt(int(time.time()) + 5)})
        cli._api.calls = 0
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, 1)
        # 假 API 返回的是 exp=now+600 的新 token → 指纹不同
        self.assertNotEqual(cli._last_refresh_sig, '',
                            '刷新后应记录指纹')
        # 新 token 够用 → 后续不该再刷
        before = cli._api.calls
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, before)

    def test_refresh_when_cache_empty(self):
        cli = self._client()
        cli._store_entitlements(None)
        before = cli._api.calls
        cli._refresh_if_expiring()
        self.assertEqual(cli._api.calls, before + 1)

    # ---------- ② WS 推送 ----------

    def test_ws_push_updates_cache_and_exp(self):
        """WS 推来的 token 要同时更新缓存和 exp。"""
        import time
        from lcu.sgp import SgpClient

        handlers = {}

        class _Ws:
            def on(self, uri, fn):
                handlers[uri] = fn

        cli = SgpClient(_FakeApi(), ws=_Ws())
        self.assertIn('/entitlements/v1/token', handlers,
                      '必须订阅 token 推送（对齐 Akari 的 events.on）')
        exp = int(time.time()) + 500
        handlers['/entitlements/v1/token'](
            {'data': {'accessToken': self._jwt(exp), 'issuer': 'x'}})
        self.assertTrue(cli._entitlements)
        self.assertEqual(cli._expires_at, float(exp),
                         '推送更新 token 时必须同时刷新 exp，否则主动刷新会误判')

    def test_ws_null_clears_cache(self):
        cli = self._client()
        cli._store_entitlements({'accessToken': self._jwt(9999999999)})
        handlers = {}

        class _Ws:
            def on(self, uri, fn):
                handlers[uri] = fn

        from lcu.sgp import SgpClient
        cli = SgpClient(_FakeApi(), ws=_Ws())
        cli._store_entitlements({'accessToken': self._jwt(9999999999)})
        handlers['/entitlements/v1/token']({'data': None})
        self.assertIsNone(cli._entitlements, 'null 推送应清空缓存')
        self.assertEqual(cli._expires_at, 0.0, 'exp 也要一起清')

    # ---------- ③ 断线 ----------

    def test_on_disconnected_clears_token_and_region(self):
        """断线必须清 token + 区服缓存（换号/换区后旧 token 必然失效）。"""
        cli = self._client()
        cli._store_entitlements({'accessToken': self._jwt(9999999999)})
        cli._server_key = 'TENCENT_TJ101'
        cli.on_disconnected()
        self.assertIsNone(cli._entitlements)
        self.assertIsNone(cli._server_key)

    def test_main_calls_sgp_on_disconnected(self):
        """主程序的断线回调必须真的调到它（接线检查，防"实现了但没接"）。"""
        src = open(os.path.join(_ROOT, 'main.py'), encoding='utf-8').read()
        start = src.find('def _on_ws_disconnected')
        self.assertGreater(start, 0)
        end = src.find('def _try_connect', start)
        body = src[start:end]
        self.assertIn('self._sgp.on_disconnected()', body,
                      '断线回调里必须清 SGP token 缓存')

    def test_worst_case_margin_covers_five_queries(self):
        """余量必须够一次 5 人查询跑完，否则查到第 4 个人就失效。

        单人最坏 = SGP_TIMEOUT 读超时 8s → 5 人 40s。
        """
        from lcu.sgp import EXPIRY_MARGIN_S, SGP_TIMEOUT
        worst = SGP_TIMEOUT[1] * 5
        self.assertGreater(EXPIRY_MARGIN_S, worst,
                           '余量 %ss 必须大于 5 人最坏耗时 %ss'
                           % (EXPIRY_MARGIN_S, worst))

    def test_subscription_state_is_queryable(self):
        """订阅状态必须能被外部查到。

        为什么需要：SgpClient 在 AppController.__init__ 里构造，早于
        log_capture.start() —— 它自己那句 print 进不了 app.log，
        "订阅成功还是失败"在日志里完全看不出来。所以要有一个可查询的入口，
        让启动后在日志接管之后再打一条确认。
        """
        from lcu.sgp import SgpClient

        class _Ws:
            def on(self, uri, fn):
                pass

        class _BadWs:
            def on(self, uri, fn):
                raise RuntimeError('boom')

        ok = SgpClient(_FakeApi(), ws=_Ws())
        self.assertTrue(ok.is_token_subscribed, '订阅成功应报告 True')
        bad = SgpClient(_FakeApi(), ws=_BadWs())
        self.assertFalse(bad.is_token_subscribed, '订阅抛异常应报告 False')
        none = SgpClient(_FakeApi())
        self.assertFalse(none.is_token_subscribed, '没传 ws 应报告 False')

    def test_main_logs_subscription_state_after_capture(self):
        """主程序必须在日志接管之后补一条订阅状态（接线检查）。

        用 `print(` 前缀一起匹配 —— 只查 `is_token_subscribed` 的话，
        把 print 删掉、留一个引用了它的无用赋值，测试照样绿（护栏没牙）。
        """
        src = open(os.path.join(_ROOT, 'main.py'), encoding='utf-8').read()
        start = src.find('log_capture.start()')
        self.assertGreater(start, 0)
        tail = src[start:start + 2000]
        self.assertIn("print('[SGP] token 订阅状态: %s'", tail,
                      '日志接管后必须真的 print 订阅状态，否则订阅失败无从发现')
        self.assertIn('is_token_subscribed', tail)


class _FakeApi:
    """只实现 /entitlements/v1/token 的假 API（供 token 生命周期测试用）。"""

    def __init__(self):
        self.calls = 0
        self._token = None

    def get(self, ep):
        if ep == '/entitlements/v1/token':
            self.calls += 1
            import time
            exp = int(time.time()) + 600
            import base64
            import json as _json
            h = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b'=').decode()
            p = base64.urlsafe_b64encode(
                _json.dumps({'exp': exp}).encode()).rstrip(b'=').decode()
            self._token = '%s.%s.sig' % (h, p)
            return {'accessToken': self._token, 'issuer': 'x'}
        if ep == '/lol-chat/v1/me':
            return {'platformId': 'TJ101'}
        return None


class TestStrengthAlgorithmTeeth(unittest.TestCase):
    """算法关键语义的行为断言（不靠源码字符串）。"""

    def test_titles_ignore_win_rate(self):
        """称号只看名次，不看胜率 —— 高分低胜率仍是千里马。

        这条是上游语义，也是用户看到的观感（截图里 75% 胜率却是"中等马"）。
        """
        players = [
            {'strength_score': {'score': 15.0}, 'win_rate': 40.0},
            {'strength_score': {'score': 8.0}, 'win_rate': 75.0},
        ]
        got = S.assign_team_titles(players, use_hex=False)
        self.assertEqual(got[0][1], '千里马', '分数最高者拿千里马，与胜率无关')
        self.assertEqual(got[1][1], '上等马')

    def test_title_order_is_strictly_by_score(self):
        """乱序输入也必须按分数降序发称号。"""
        players = [
            {'strength_score': {'score': 6.0}},
            {'strength_score': {'score': 15.0}},
            {'strength_score': {'score': 10.0}},
        ]
        got = S.assign_team_titles(players, use_hex=False)
        self.assertEqual(got[1][1], '千里马')
        self.assertEqual(got[2][1], '上等马')
        self.assertEqual(got[0][1], '中等马')


if __name__ == '__main__':
    unittest.main(verbosity=2)
