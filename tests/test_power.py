"""合成战绩与模拟 Win32，禁止测试访问真实进程、屏幕和客户端。"""

from copy import deepcopy

import pytest

from dadan.power import Power, locate
from dadan.rating import strength_score, window


class Client:
    def __init__(self, histories, details=None):
        self.histories = histories
        self.details = details or {}
        self.queries = []
        self.detail_queries = []

    def history(self, puuid, count):
        self.queries.append((puuid, count))
        data = self.histories[puuid]
        if isinstance(data, Exception):
            raise data
        return data

    def raw_detail(self, game_id):
        self.detail_queries.append(game_id)
        return self.details.get(game_id)


def snapshot(*ids, queue=2400):
    return dict(phase='ChampSelect', session_id='s', queue_id=queue, team=[
        dict(puuid=uid, floor=i, is_me=uid == 'p1') for i, uid in enumerate(ids, 1)
    ])


def match(gid=1, *, queue=2400, players=10, won=True):
    game = dict(gameId=gid, gameMode='KIWI' if queue == 2400 else 'ARAM',
                queueId=queue, gameDuration=1200, participantIdentities=[], participants=[])
    for i in range(1, players + 1):
        game['participantIdentities'].insert(0, dict(participantId=str(i), player={'puuid': f'p{i}'}))
        stats = dict(kills=11-i, deaths=i, assists=5, win=won if i <= 5 else not won,
                     totalDamageDealtToChampions=32000-i*2400, totalDamageTaken=15000,
                     goldEarned=9000, totalMinionsKilled=55, damageSelfMitigated=12000,
                     damageDealtToTurrets=580, damageDealtToObjectives=720)
        game['participants'].append(dict(participantId=i, teamId=100 if i <= 5 else 200, stats=stats))
    return game


ON = dict(team_power_panel=True)


def test_kiwi_custom_same_samples_titles_and_format():
    games = [match(), match(2, won=False), match(3, queue=450), match(4), match(5), match()]
    games[3]['gameDuration'] = 299
    for player in games[4]['participants'][:5]:
        player['stats']['teamEarlySurrendered'] = True
    original = deepcopy(games)
    ids = [f'p{i}' for i in range(1, 6)]
    client = Client(dict.fromkeys(ids, games))
    power = Power()
    rows = power.refresh(client, snapshot(*ids, queue=3270), ON)
    assert games == original
    assert [r['title'].split()[-1] for r in rows] == list(strength_score.TEAM_TITLES)
    assert rows[0]['samples'] == 2 and rows[0]['me'] and rows[0]['floor'] == 1
    assert rows[0]['win'] == '50%' and rows[0]['kda'] == '15.00'
    assert [r['score'] for r in rows] == ['3274', '2929', '2593', '2289', '2035']
    assert client.detail_queries == []
    text = power.chat_text(rows)
    assert len(text.splitlines()) == 5
    assert text.startswith('1楼 🦄 千里马 海斗胜率50% KDA15.00 海斗战力' + rows[0]['score'])


def test_regular_queue_filters_and_handles_nested_summary():
    game = match(queue=450)
    data = [{'json': game}, match(2, won=False)]
    row, = Power().refresh(Client({'p1': data}), snapshot('p1', queue=450), ON)
    assert row['fetch'] == 'ok' and row['samples'] == 1 and row['win'] == '100%'
    assert row['score'] == '12.2'
    assert '胜率100% KDA15.00 综合评分' in Power.chat_text([row])


def test_service_snapshot_and_history_with_fake_transport():
    from dadan.client import Client as Service

    session = dict(gameId=123, queueId=3270, localPlayerCellId=0, myTeam=[
        dict(cellId=0, championId=1),
        dict(cellId=1, puuid='p2', nameVisibilityType='VISIBLE'),
        dict(cellId=2, puuid='p3', nameVisibilityType='HIDDEN'),
    ])
    paths = {
        '/lol-summoner/v1/current-summoner': {'puuid': 'p1'},
        '/lol-gameflow/v1/gameflow-phase': 'ChampSelect',
        '/lol-champ-select/v1/session': session,
        '/lol-match-history/v1/products/lol/p1/matches?begIndex=0&endIndex=20':
            {'games': {'games': [match(players=1)]}},
        '/lol-match-history/v1/games/1': match(),
        '/lol-match-history/v1/products/lol/p2/matches?begIndex=0&endIndex=20':
            {'games': {'games': []}},
    }
    calls = []

    class Transport:
        generation = 1

        def connect(self): pass
        def close(self): pass

        def request(self, method, path, data=None, *, image=False):
            calls.append((method, path))
            return paths[path]

    client = Service(transport=Transport())
    power = Power()
    state = client.snapshot()
    rows = power.refresh(client, state, ON)
    assert [r['fetch'] for r in rows] == ['ok', 'empty', 'failed']
    assert rows[0]['me'] and rows[0]['samples'] == 1 and rows[0]['score_label'] == '海斗战力'
    assert rows == power.refresh(client, state, ON)
    assert calls == [('GET', path) for path in paths]
    client.close()


def test_history_failures_are_distinct_and_hidden_rows_are_not_queried():
    snap = snapshot('p1', 'p2', 'p3', 'p4', '')
    snap['team'][3]['nameVisibilityType'] = 'HIDDEN'
    client = Client({'p1': [], 'p2': None, 'p3': TimeoutError()})
    rows = Power().refresh(client, snap, ON)
    assert client.queries == [('p1', 20), ('p2', 20), ('p3', 20)]
    assert [r['fetch'] for r in rows] == ['empty'] + ['failed'] * 4
    assert all(r['score'] == r['win'] == r['kda'] == '--' for r in rows)
    assert Power.chat_text(rows).count('查询失败') == 4
    assert Power.chat_text(rows).count('无战绩') == 1
    assert '萌新上线' in rows[0]['title'] and '萌新上线' not in rows[1]['title']


@pytest.mark.parametrize('history', [[{}], [match(players=1)], [match(players=5)], ['bad'], {}])
def test_missing_details_never_use_regular_rating(history):
    row, = Power().refresh(Client({'p1': history}), snapshot('p1'), ON)
    assert row['fetch'] == 'failed' and row['score'] == '--' and row['samples'] == 0


def test_detail_budget_and_deduplication():
    partial = [match(i, players=2) for i in range(1, 21)]
    client = Client({'p1': partial, 'p2': partial}, {i: match(i) for i in range(1, 21)})
    power = Power()
    rows = power.refresh(client, snapshot('p1', 'p2'), ON)
    assert [r['samples'] for r in rows] == [3, 3]
    assert client.detail_queries == [1, 2, 3]
    assert all(r['fetch'] == 'ok' for r in rows)
    queries = client.detail_queries.copy()
    assert power.refresh(client, snapshot('p1', 'p2'), ON) == rows
    assert client.detail_queries == queries


def test_details_only_for_eligible_confirmed_matches():
    history = [match(i, players=1) for i in range(1, 6)]
    history[0]['gameDuration'] = 299
    history[1]['participants'][0]['stats']['gameEndedInEarlySurrender'] = True
    history[2]['participantIdentities'][0]['player']['puuid'] = 'other'
    history[3]['gameMode'] = 'ARAM'
    client = Client({'p1': history}, {5: match(999)})
    row, = Power().refresh(client, snapshot('p1'), ON)
    assert row['fetch'] == 'failed'
    assert client.detail_queries == [5]


def test_mode_missing_in_snapshot_and_no_matching_history():
    client = Client({'p1': [match(queue=450)]})
    row, = Power().refresh(client, snapshot('p1'), ON)
    assert row['fetch'] == 'empty' and row['score_label'] == '海斗战力'
    client = Client({'p1': [match()]})
    row, = Power().refresh(client, dict(snapshot('p1', queue=0), game_mode='kiwi'), ON)
    assert row['fetch'] == 'ok' and row['score_label'] == '海斗战力'


def test_reorder_and_invalidation():
    client = Client({'p1': [match()], 'p2': [], 'p3': []})
    power = Power()
    snap = snapshot('p1', 'p2')
    assert power.refresh(client, snap, {}) == [] and not client.queries
    rows = power.refresh(client, snap, ON)
    rows[0]['title'] = 'changed'
    assert power.refresh(client, snap, ON)[0]['title'] == '🦄 千里马'
    snap['team'][0]['floor'], snap['team'][1]['floor'] = 2, 1
    assert power.refresh(client, snap, ON)[1]['me']
    assert len(client.queries) == 2
    power.refresh(client, snapshot('p1', 'p3'), ON)
    assert len(client.queries) == 3
    assert not power.refresh(client, dict(snap, phase='Lobby'), ON)
    power.refresh(client, snap, ON)
    power.refresh(client, dict(snap, session_id='new'), ON)
    assert len(client.queries) == 7
    power.reset()
    for count in (1, 1000, 'bad'):
        power.refresh(client, snapshot('p1'), dict(ON, team_power_fetch_count=count))
    assert client.queries[-3:] == [('p1', 5), ('p1', 50), ('p1', 20)]


def test_location_moves_scales_and_hides_without_client(monkeypatch):
    rect = [-1280, 10, 1280, 720]
    monkeypatch.setattr(window, '_client_rect', lambda: rect)
    assert locate(1) == dict(x=-1010, y=270, width=240, height=68, step=pytest.approx(79.812))
    five = locate(5)
    assert five['y'] + five['height'] / 2 == pytest.approx(304, abs=1)
    rect[:] = [10, 20, 1920, 1080]
    assert locate(5)['x'] == 415 and locate(5)['step'] == pytest.approx(119.718)
    rect[:] = [0, 0, 220, 160]
    assert locate(5) is None
    rect.clear()
    assert locate(1) is None and locate(0) is None and locate(6) is None


def test_foreground_window_checks_use_fake_api_only(monkeypatch):
    class Fake:
        def GetForegroundWindow(self): return 42
        def IsWindowVisible(self, hwnd): return True
        def IsIconic(self, hwnd): return False

        def GetClassNameW(self, hwnd, name, length):
            name.value = 'RCLIENT'
            return len(name.value)

        def GetClientRect(self, hwnd, rect):
            rect._obj.right, rect._obj.bottom = 1280, 720
            return True

        def ClientToScreen(self, hwnd, point):
            point._obj.x, point._obj.y = -1280, 10
            return True

    fake = Fake()
    monkeypatch.setattr(window, '_user32', lambda: fake)
    monkeypatch.setattr(window.sys, 'platform', 'win32')
    assert locate(1)['x'] == -1010
    fake.IsIconic = lambda hwnd: True
    assert locate(1) is None
    fake.IsIconic = lambda hwnd: False
    fake.GetClassNameW = lambda *args: 0
    assert locate(1) is None
