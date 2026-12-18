"""All traffic, process access and launch operations are synthetic."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from dadan.client import Cancelled, Client
from dadan.flow import Flow
from dadan.game import local
from dadan.game.actions import PHASE, READY, SESSION, QUEUE
from dadan.game.local import Rejected, Unavailable
from dadan.presentation import clean_log


ME = '/lol-summoner/v1/current-summoner'
HISTORY = '/lol-match-history/v1/products/lol/{}/matches?begIndex=0&endIndex={}'
ASSET = '/lol-game-data/assets/'
_NATIVE_STARTFILE = getattr(local.os, 'startfile', None)


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail('No access to real services in tests')

    monkeypatch.setenv('DADAN_OFFLINE', '1')
    monkeypatch.setattr(local.psutil, 'process_iter', deny)
    monkeypatch.setattr(local.psutil, 'Process', deny)
    monkeypatch.setattr(local.os, 'startfile', deny, raising=False)
    monkeypatch.setattr(local.requests, 'Session', deny)
    monkeypatch.setattr(local, '_process_binding', lambda folder: None)


class Fake:
    generation = 1

    def __init__(self):
        self.data = {ME: dict(puuid='mine', gameName='测试', tagLine='abc', profileIconId=7),
                     PHASE: 'Lobby', READY: dict(state='InProgress', playerResponse='None', timer=9),
                     SESSION: dict(id='select1', localPlayerCellId=0, queueId=2400,
                                   bench=[None, 35, {'championId': 11}, 11, -1, 60001],
                                   myTeam=[dict(cellId=0, championId=3), dict(cellId=1, puuid='ally'),
                                           dict(cellId=2, nameVisibilityType='HIDDEN', puuid='private')],
                                   allowSubsetChampionPicks=True, subsetChampionIds=[2, 5],
                                   actions=[[dict(type='pick', actorCellId=0, id=0,
                                                  completed=False, isInProgress=True)]])}
        self.writes = []
        self.gets = []
        self.on_write = lambda: None
        self.close = Mock()
        self.connect = Mock()
        self.launch = Mock(return_value=('ok', '模拟启动'))

    def request(self, method, path, data=None, *, image=False):
        if method == 'GET':
            self.gets.append(path)
            value = self.data.get(path)
            if isinstance(value, Exception):
                raise value
            return deepcopy(value)
        self.writes.append((method, path, data))
        self.on_write()


def use_ambiguous_candidates(session, ids):
    session.pop('subsetChampionIds', None)
    session['availableChampionIds'] = ids


@pytest.fixture
def pair():
    f = Fake()
    return Client(transport=f), f


@pytest.fixture
def mock_install():
    with TemporaryDirectory() as directory:
        yield Path(directory)


def test_disconnected_never_discovers_or_launches():
    c = Client()
    assert not c.snapshot()['connected']
    assert not c.is_fresh()
    assert c.perform(dict(kind='launch'))[0] == 'skip'
    assert c.perform(dict(kind='quit'))[0] == 'failed'
    assert not c.profile() and not c.matches() and not c.detail('11')
    c.close()


def test_verified_local_transport(monkeypatch, mock_install):
    tmp_path = mock_install
    monkeypatch.setattr(local, '_running_folders', lambda: iter([tmp_path]))
    monkeypatch.delenv('DADAN_OFFLINE')
    process = Mock()
    process.name.return_value = 'LeagueClient.exe'
    process.exe.return_value = str(tmp_path / 'LeagueClient.exe')
    process.username.return_value = 'test'
    monkeypatch.setattr(local.psutil, 'Process', Mock(return_value=process))
    session = Mock()
    monkeypatch.setattr(local.requests, 'Session', Mock(return_value=session))
    path = tmp_path / 'lockfile'
    for content in ['bad', 'LeagueClient:1:65536:test:https', 'Other:1:1234:test:https',
                    'LeagueClient:1:1234:test:http']:
        path.write_text(content)
        assert local._binding(tmp_path) is None
    path.write_text('LeagueClient:1:1234:test:https')
    io = local.Local(game_dir=tmp_path)
    io.connect()
    assert session.trust_env is False and session.verify == local._CA
    assert local.Path(session.verify).is_file()
    session.request.return_value.status_code = 302
    with pytest.raises(Rejected):
        io.request('GET', PHASE)
    args, kwargs = session.request.call_args
    assert args == ('GET', 'https://127.0.0.1:1234' + PHASE)
    assert kwargs['allow_redirects'] is False and kwargs['timeout']
    session.request.side_effect = local.requests.Timeout('sensitive')
    with pytest.raises(Unavailable) as error:
        io.request('POST', QUEUE)
    assert 'sensitive' not in str(error.value)
    io.close()
    assert session.auth is None
    process.exe.return_value = str(tmp_path / 'another' / 'LeagueClient.exe')
    assert local._binding(tmp_path) is None


def test_empty_connection_file_and_throttled_retry(monkeypatch, mock_install):
    monkeypatch.delenv('DADAN_OFFLINE')
    monkeypatch.setattr(local, '_running_folders', lambda: iter([mock_install]))
    io=local.Local(game_dir=mock_install)
    (mock_install/'lockfile').touch()
    for _ in range(2):
        with pytest.raises(Unavailable,match='连接文件为空'):
            io.connect()
    (mock_install/'lockfile').write_text('invalid')
    io._next_search=0
    with pytest.raises(Unavailable,match='未通过校验'):
        io.connect()


def test_leftover_file_restores_login_after_client_exit(monkeypatch, mock_install):
    monkeypatch.delenv('DADAN_OFFLINE')
    running = []
    monkeypatch.setattr(local, '_running_folders', lambda: iter(running))
    folder = mock_install / 'LeagueClient'
    folder.mkdir()
    (folder / 'lockfile').touch()
    io = local.Local(game_dir=mock_install)
    for active in (False, True, False):
        running[:] = [folder] if active else []
        io._next_search = 0
        snapshot = Client(transport=io).snapshot()
        assert not snapshot['connected']
        assert snapshot['error'] == ('客户端已运行，连接文件为空' if active else '等待本机英雄联盟客户端启动并登录')


def test_mismatched_directory_does_not_use_unrelated_file(monkeypatch, mock_install):
    monkeypatch.delenv('DADAN_OFFLINE')
    monkeypatch.setattr(local, '_running_folders', lambda: iter([mock_install / 'other']))
    (mock_install / 'lockfile').touch()
    snapshot = Client(game_dir=mock_install).snapshot()
    assert not snapshot['connected'] and '目录不匹配' in snapshot['error']


def test_already_running_client_never_relaunched(monkeypatch,mock_install):
    monkeypatch.delenv('DADAN_OFFLINE')
    running=Mock(info={'name':'LeagueClient.exe'})
    monkeypatch.setattr(local.psutil,'process_iter',lambda _:iter([running]))
    monkeypatch.setattr(local,'_owned_client',lambda p:mock_install)
    assert local.Local().launch()[0]=='skip'


@pytest.mark.skipif(local.os.name != 'nt', reason='Windows launcher')
def test_only_normal_launcher_is_opened(mock_install, monkeypatch):
    tmp_path = mock_install
    start = Mock()
    monkeypatch.setattr(local.psutil,'process_iter',lambda _:iter(()))
    monkeypatch.setattr(local.os, 'startfile', start)
    monkeypatch.delenv('DADAN_OFFLINE')
    bad = tmp_path / 'other.exe'
    bad.touch()
    assert local.Local(launcher=bad).launch()[0] == 'failed'
    start.assert_not_called()
    valid = tmp_path / 'TCLS' / 'client.exe'
    valid.parent.mkdir()
    valid.touch()
    assert local.Local(launcher=valid).launch()[0] == 'ok'
    start.assert_called_once_with(str(valid), 'open', '', str(valid.parent))


@pytest.mark.skipif(local.os.name != 'nt', reason='Windows launcher')
@pytest.mark.parametrize('choice', ['automatic', 'install', 'client', 'older_layout', 'explicit'])
def test_login_program_precedes_client_binary(mock_install, monkeypatch, choice):
    monkeypatch.delenv('DADAN_OFFLINE')
    monkeypatch.delenv('DADAN_LAUNCHER', raising=False)
    monkeypatch.delenv('DADAN_GAME_DIR', raising=False)
    monkeypatch.setattr(local.psutil, 'process_iter', lambda _: iter(()))
    start = Mock()
    monkeypatch.setattr(local.os, 'startfile', start)
    client = mock_install / 'LeagueClient' / 'LeagueClient.exe'
    login = mock_install / 'TCLS' / 'client.exe'
    older = mock_install / 'Launcher' / 'Client.exe'
    for path in (client, older, login):
        path.parent.mkdir()
        if path != login or choice != 'older_layout':
            path.touch()
    if choice == 'automatic':
        monkeypatch.setattr(local, '_locations', lambda _: iter([mock_install]))
        folder = None
    else:
        folder = mock_install if choice == 'install' else client.parent
    explicit = older if choice == 'explicit' else None
    expected = older if choice in ('older_layout', 'explicit') else login
    assert local.Local(game_dir=folder, launcher=explicit).launch()[0] == 'ok'
    start.assert_called_once_with(str(expected), 'open', '', str(expected.parent))


@pytest.mark.skipif(_NATIVE_STARTFILE is None, reason='Windows launcher')
@pytest.mark.parametrize('name,arguments', [
    ('client.exe', ''), ('LeagueClient.exe', ''),
    ('RiotClientServices.exe', '--launch-product=league_of_legends --launch-patchline=live'),
])
def test_launcher_arguments_pass_native_windows_validation(mock_install, monkeypatch, name, arguments):
    monkeypatch.delenv('DADAN_OFFLINE')
    monkeypatch.setattr(local.psutil, 'process_iter', lambda _: iter(()))
    launcher = mock_install / ('TCLS' if name == 'client.exe' else 'program') / name
    launcher.parent.mkdir()
    launcher.touch()
    missing = mock_install / 'absent-launcher.exe'
    assert not missing.exists()
    calls = []

    def validate(filepath, operation, args, cwd):
        calls.append((filepath, operation, args, cwd))
        # An absent target reaches Windows only when Python accepted the argument
        # types. It cannot launch a process, even if this regression returns.
        with pytest.raises(OSError):
            _NATIVE_STARTFILE(str(missing), operation, args, cwd)

    monkeypatch.setattr(local.os, 'startfile', validate)
    assert local.Local(launcher=launcher).launch()[0] == 'ok'
    assert calls == [(str(launcher), 'open', arguments, str(launcher.parent))]


def test_account_scope_and_freshness(pair):
    c, f = pair
    assert c.perform(dict(kind='launch'))[0] == 'ok'
    first = c.snapshot()
    assert first['account_id'] == 'mine' and c.is_fresh() and not c.is_fresh(-1)
    assert c.perform(dict(kind='launch'))[0] == 'skip'
    f.data[ME]['puuid'] = 'next'
    assert c.perform(dict(kind='queue', session_id=first['session_id']))[0] == 'skip'
    f.data[PHASE] = Unavailable('超时')
    state = c.snapshot()
    assert not state['connected'] and state['error'] == '超时' and not c.is_fresh()
    assert not state['account_id'] and not state['team'] and not f.writes


@pytest.mark.parametrize('phase,kind,method,url', [
    ('Lobby', 'queue', 'POST', QUEUE),
    ('ReadyCheck', 'accept', 'POST', READY + '/accept'), ('ReadyCheck', 'decline', 'POST', READY + '/decline'),
    ('EndOfGame', 'return', 'POST', '/lol-lobby/v2/play-again'),
    ('Lobby', 'quit', 'POST', '/process-control/v1/process/quit'),
])
def test_single_write_only_in_proper_phase(pair, phase, kind, method, url):
    c, f = pair
    f.data[PHASE] = phase
    s = c.snapshot()
    if phase == 'ReadyCheck':
        assert (s['ready_response'], s['ready_seconds'], s['ready_state']) == ('None', 9, 'InProgress')
    action = dict(kind=kind, session_id=s['session_id'])
    assert c.perform(action)[0] == 'ok'
    f.data[PHASE] = 'InProgress'
    assert c.perform(action)[0] == 'skip'
    assert f.writes == [(method, url, None)]


def test_owned_queue_can_cancel_before_poll(pair):
    c,f=pair
    s=c.snapshot()
    assert c.perform(dict(kind='queue',session_id=s['session_id']))[0]=='ok'
    f.data[PHASE]='Matchmaking'
    assert c.perform(dict(kind='cancel_queue',session_id=s['session_id']))[0]=='ok'
    assert [w[:2] for w in f.writes]==[('POST',QUEUE),('DELETE',QUEUE)]
    assert c.perform(dict(kind='cancel_queue',session_id=s['session_id']))[0]=='skip'


def test_stop_after_queue_accepted_before_response(pair):
    c,f=pair
    s=c.snapshot()
    permit=[True]
    def accepted():
        f.data[PHASE]='Matchmaking'
        permit[0]=False
    f.on_write=accepted
    result=c.perform(dict(kind='queue',session_id=s['session_id'],allowed=lambda:permit[0]))
    assert result[0]=='skip'
    assert [w[:2] for w in f.writes]==[('POST',QUEUE),('DELETE',QUEUE)]
    assert c._search is None


def test_never_cancel_another_account_or_connection(pair):
    c,f=pair
    s=c.snapshot()
    assert c.perform(dict(kind='queue',session_id=s['session_id']))[0]=='ok'
    f.data[PHASE]='Matchmaking'
    f.generation+=1
    assert c.perform(dict(kind='cancel_queue',session_id=s['session_id']))[0]=='skip'
    assert len(f.writes)==1


def test_cancel_guard_checked_after_snapshot(pair):
    c,f=pair
    f.data[PHASE]='ReadyCheck'
    permit=[True]
    read=f.request
    def block(method,path,data=None,**kwargs):
        if path==PHASE:
            permit[0]=False
        return read(method,path,data,**kwargs)
    f.request=block
    assert c.perform(dict(kind='accept',allowed=lambda:permit[0]))[0]=='skip'
    assert not f.writes


def test_ready_check_can_reverse_response_but_skips_duplicate(pair):
    c, f = pair
    f.data[PHASE] = 'ReadyCheck'
    f.data[READY]['playerResponse'] = 'Accepted'
    assert c.perform(dict(kind='accept'))[0] == 'skip' and not f.writes
    assert c.perform(dict(kind='decline'))[0] == 'ok'
    assert f.writes[-1] == ('POST', READY + '/decline', None)
    f.data[READY]['playerResponse'] = 'Declined'
    assert c.perform(dict(kind='decline'))[0] == 'skip'
    assert c.perform(dict(kind='accept'))[0] == 'ok'
    assert f.writes[-1] == ('POST', READY + '/accept', None)
    f.data[READY]['playerResponse'] = 'None'
    f.on_write = Mock(side_effect=Unavailable('超时'))
    assert c.perform(dict(kind='accept'))[0] == 'unknown' and len(f.writes) == 3
    f.on_write = Mock(side_effect=Rejected('错误'))
    assert c.perform(dict(kind='accept'))[0] == 'failed'


def test_selection_and_readback(pair):
    c, f = pair
    f.data[PHASE] = 'ChampSelect'
    session = f.data[SESSION]
    state = c.snapshot()
    assert state['current'] == 3 and state['bench'] == [35, 11] and not state['locked']
    assert state['my_side'] == '蓝方' and state['game_mode'] == 'KIWI'
    assert [p['puuid'] for p in state['team']] == ['mine', 'ally', '']
    state['team'][2]['puuid'] = 'private'
    assert c.history('private', 5) is None
    assert c.perform(dict(kind='pick', candidates=[42]))[0] == 'skip'
    pick = session['actions'][0][0]
    f.on_write = lambda: pick.update(completed=True, championId=5)
    status, message = c.perform(dict(kind='pick', candidates=[42, 5, 2], hero_names={5: '安妮'}))
    assert (status, message) == ('ok', '已锁定安妮')
    assert f.writes == [('PATCH', SESSION + '/actions/0', dict(championId=5, completed=True))]
    assert c.perform(dict(kind='swap', target=17))[0] == 'skip'
    session['isLegacyChampSelect'] = False
    f.on_write = lambda: session['myTeam'][0].update(championId=11)
    status, message = c.perform(dict(kind='swap', target=11, hero_names={11: '易'}))
    assert (status, message) == ('ok', '已交换到易')
    assert f.writes[-1][1] == '/lol-lobby-team-builder/champ-select/v1/session/bench/swap/11'


def test_red_side_and_arena_side_are_reported_correctly(pair):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    f.data[SESSION]['localPlayerCellId']=6
    assert c.snapshot()['my_side']=='红方'
    f.data[SESSION]['queueId']=1700
    assert c.snapshot()['my_side']==''


def test_no_blind_lock_or_false_success(pair):
    c, f = pair
    f.data[PHASE] = 'ChampSelect'
    session = f.data[SESSION]
    session.pop('subsetChampionIds')
    f.data['/lol-champ-select/v1/pickable-champion-ids'] = list(range(1, 101))
    assert c.perform(dict(kind='pick', candidates=[3], fallback=True))[0] == 'skip'
    assert not f.writes
    session['subsetChampionIds'] = [5, 6]
    assert c.perform(dict(kind='pick', fallback=True))[0] == 'unknown'
    assert len(f.writes) == 1 and f.writes[0][2]['championId'] == 5


@pytest.mark.parametrize(('candidates','fallback','expected'), [
    ([90, 5], False, 90),
    ([999], True, 5),
])
def test_explicit_large_subset_picks_by_preference_or_first_candidate(pair,candidates,fallback,expected):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(subsetChampionIds=[5,6,7,8,90],myTeam=[dict(cellId=0,championId=0)])
    f.card=Mock(side_effect=AssertionError('explicit candidates need no mouse input'))
    f.on_write=lambda:session['actions'][0][0].update(completed=True,championId=expected)
    result=c.perform(dict(kind='pick',candidates=candidates,fallback=fallback,card_click=True,
                          allowed=lambda:True))
    assert result[0]=='ok'
    assert f.writes==[('PATCH',SESSION+'/actions/0',{'championId':expected,'completed':True})]
    f.card.assert_not_called()


@pytest.mark.parametrize(('pickable','trigger'), [
    pytest.param([], '客户端候选为空', id='empty'),
    pytest.param(list(range(1,101)), '客户端候选超过5项', id='account-roster'),
])
def test_pick_diagnostic_distinguishes_enabled_setting_from_queue_block(pair,pickable,trigger):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session['queueId']=9999
    session.pop('subsetChampionIds')
    session['myTeam'][0]['championId']=0
    f.data['/lol-champ-select/v1/pickable-champion-ids']=pickable
    f.card=Mock()
    flow=Flow()
    flow.start()
    settings=dict(auto_select_champion=True,preferred_champions=[3,5],foreground_card_click=True)
    receipts=[]
    for now in (0,3):
        actions=flow.tick(c.snapshot(),settings,now)
        assert len(actions)==1
        action=actions[0]
        assert action['foreground_card_click'] is True and action['card_click'] is False
        status,message=c.perform(dict(action,allowed=lambda:True))
        assert status=='skip'
        for field in (f"actionId={action['id']}",'queueId=9999','自动候选数=2',
                      f'客户端候选数={len(pickable)}','allowSubset=是',
                      'foregroundCardClick=是','cardClick=否','当前英雄=0',
                      f'触发={trigger}','队列不在点卡支持列表'):
            assert field in message
        assert '前台点卡未启用' not in message
        assert clean_log(message)==message
        receipts.append((action['id'],message))
        flow.result(action,status,now)
        assert flow.tick(c.snapshot(),settings,now+1)==[]
    assert receipts[0][0]!=receipts[1][0]
    assert receipts[0][1]!=receipts[1][1]
    assert not f.writes
    f.card.assert_not_called()


def test_pick_diagnostic_reports_disabled_setting_in_supported_queue(pair):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,101)))
    f.card=Mock()
    flow=Flow()
    flow.start()
    settings=dict(auto_select_champion=True,foreground_card_click=False)
    action,=flow.tick(c.snapshot(),settings,0)
    status,message=c.perform(dict(action,allowed=lambda:True))
    assert status=='skip'
    assert 'queueId=3270' in message
    assert 'foregroundCardClick=否' in message and 'cardClick=否' in message
    assert '点卡动作未获准' in message
    assert '队列不在点卡支持列表' not in message
    assert clean_log(message)==message
    assert not f.writes
    f.card.assert_not_called()


def test_pick_diagnostic_marks_unavailable_candidate_count_unknown(pair):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session['queueId']=9999
    session.pop('subsetChampionIds')
    session['myTeam'][0]['championId']=0
    f.data['/lol-champ-select/v1/pickable-champion-ids']=Unavailable('synthetic failure')
    f.card=Mock()
    flow=Flow()
    flow.start()
    settings=dict(auto_select_champion=True,foreground_card_click=True)
    action,=flow.tick(c.snapshot(),settings,0)
    status,message=c.perform(dict(action,allowed=lambda:True))
    assert status=='skip'
    assert '客户端候选数=未知' in message
    assert '触发=客户端候选接口不可用' in message
    assert 'foregroundCardClick=是' in message and 'cardClick=否' in message
    assert '队列不在点卡支持列表' in message
    assert clean_log(message)==message
    assert not f.writes
    f.card.assert_not_called()


def test_pick_diagnostic_survives_foreground_skip_and_retry(pair):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,101)))
    f.card=Mock(return_value=CardResult('skip','请保持游戏客户端在前台，未发送点击',
                                       '候选 1/10，窗口 1280×720'))
    settings=dict(auto_select_champion=True,foreground_card_click=True)
    flow=Flow()
    flow.start()
    assert flow.tick(c.snapshot(),settings,0)==[]
    messages=[]
    for now in (1.2,4.3):
        action,=flow.tick(c.snapshot(),settings,now)
        status,message=c.perform(dict(action,allowed=lambda:True))
        assert status=='skip'
        for field in ('请保持游戏客户端在前台','queueId=3270','客户端候选数=100',
                      'foregroundCardClick=是','cardClick=是','触发=客户端候选超过5项',
                      f"actionId={action['id']}",'点卡入口拦截=无'):
            assert field in message
        assert clean_log(message)==message
        messages.append(message)
        flow.result(action,status,now)
    assert messages[0]!=messages[1]
    assert f.card.call_count==2 and not f.writes


@pytest.mark.parametrize(('error','status','message'), [
    (Unavailable('synthetic failure'),'unknown','客户端没有确认操作结果，请查看客户端'),
    (Rejected('模拟拒绝'),'failed','模拟拒绝'),
    (Cancelled('模拟取消'),'skip','操作已取消'),
])
def test_pick_diagnostic_preserves_exception_status_without_retry(pair,error,status,message):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,101)))
    f.card=Mock(side_effect=error)
    result=c.perform(dict(id=42,kind='pick',card_click=True,foreground_card_click=True,
                          allowed=lambda:True))
    assert result[0]==status and result[1].startswith(message)
    for field in ('actionId=42','queueId=3270','客户端候选数=未知',
                  'foregroundCardClick=是','cardClick=是','触发=操作异常'):
        assert field in result[1]
    assert clean_log(result[1])==result[1]
    assert f.card.call_count==1 and not f.writes


def test_foreground_fallback_explicit_and_verified(pair,monkeypatch):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    s=f.data[SESSION]
    s['myTeam'][0]['championId']=0
    use_ambiguous_candidates(s,list(range(1,100)))
    f.card=Mock(return_value=True)
    action=dict(kind='pick',allowed=lambda:True)
    assert c.perform(action)[0]=='skip'
    action['card_click']=True
    s['queueId']=420
    assert c.perform(action)[0]=='skip'
    assert not f.card.called
    s['queueId']=3270
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    assert c.perform(action)[0]=='unknown'
    assert f.card.call_count==10
    def lock(allowed,candidate=0):
        s['actions'][0][0].update(completed=True,championId=27)
        return True
    f.card=lock
    assert c.perform(action)[0]=='ok'
    assert c.perform(action)[0]=='skip'
    assert not f.writes


def test_pick_readback_failure_uses_one_verified_card_fallback(pair,monkeypatch):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,subsetChampionIds=[5],myTeam=[dict(cellId=0,championId=0)])

    def click(_allowed,candidate=0):
        session['actions'][0][0].update(completed=True,championId=5)
        return True

    f.card=Mock(side_effect=click)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',candidates=[5],card_click=True,allowed=lambda:True,
                          hero_names={5:'安妮'}))
    assert result==('ok','客户端已锁定安妮')
    assert f.card.call_count==1
    assert len(f.writes)==1 and f.writes[0][0]=='PATCH'


@pytest.mark.parametrize('queue',(3270,2400))
def test_card_fallback_can_choose_when_no_preference_matches(pair,monkeypatch,queue):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=queue,subsetChampionIds=[5,6],myTeam=[dict(cellId=0,championId=0)])

    def click(_allowed,candidate=0):
        session['actions'][0][0].update(completed=True,championId=6)
        return True

    f.card=Mock(side_effect=click)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',candidates=[99],fallback=False,card_click=True,
                          allowed=lambda:True,hero_names={6:'安妮'}))
    assert result==('ok','客户端已锁定安妮')
    assert f.card.call_count==1 and not f.writes


def test_partial_card_input_is_read_back_and_not_reported_as_skipped(pair,monkeypatch):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    reads_at_click=[]
    def partial(_allowed,candidate=0):
        reads_at_click.append(len(f.gets))
        return CardResult('unknown','鼠标输入未完整发送，请手动选择英雄')
    f.card=Mock(side_effect=partial)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True))
    assert result[0]=='unknown' and '未继续扫描' in result[1]
    assert f.gets[reads_at_click[0]:]==[SESSION]*4
    assert f.card.call_count==1 and not f.writes


def test_card_preselection_is_completed_without_a_second_click(pair,monkeypatch):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    pick=session['actions'][0][0]
    def click(_allowed,candidate=0):
        pick.update(championId=27,completed=False)
        session['myTeam'][0]['championId']=27
        return CardResult('sent','已发送一次前台点卡','1280×720，点击输入 2/2')
    f.card=Mock(side_effect=click)
    f.on_write=lambda:pick.update(completed=True)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True,hero_names={27:'炼金术士'}))
    assert result==('ok','已选中并锁定炼金术士')
    assert f.card.call_count==1
    assert f.writes==[('POST',SESSION+'/actions/0/complete',None)]


@pytest.mark.parametrize('change',['account','session','champion','turn','phase'])
def test_card_preselection_never_completes_after_state_changes(pair,monkeypatch,change):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    pick=session['actions'][0][0]
    def click(_allowed,candidate=0):
        pick.update(championId=27,completed=False)
        return CardResult('sent','已发送一次前台点卡')
    f.card=Mock(side_effect=click)
    read=f.request
    def changed(method,path,data=None,**kwargs):
        if f.card.called and path==PHASE:
            if change=='account': f.data[ME]['puuid']='new-account'
            elif change=='session': session['id']='another-selection'
            elif change=='champion': pick['championId']=5
            elif change=='turn': pick['isInProgress']=False
            elif change=='phase': f.data[PHASE]='InProgress'
        return read(method,path,data,**kwargs)
    f.request=changed
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True))
    assert result[0]=='unknown' and not f.writes
    assert f.card.call_count==1


def test_pending_preselection_finishes_without_any_mouse_input(pair,monkeypatch):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    pick=f.data[SESSION]['actions'][0][0]
    pick.update(championId=27,completed=False)
    f.card=Mock(side_effect=AssertionError('preselected hero needs no click'))
    f.on_write=lambda:pick.update(completed=True)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True,hero_names={27:'炼金术士'}))
    assert result==('ok','已选中并锁定炼金术士')
    assert not f.card.called
    assert f.writes==[('POST',SESSION+'/actions/0/complete',None)]


def test_card_readback_allows_client_selection_to_arrive_later(pair,monkeypatch):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    f.card=Mock(return_value=CardResult('sent','已发送一次前台点卡','1280×720，点击输入 2/2'))
    read=f.request
    reads_after_click=[]
    def delayed(method,path,data=None,**kwargs):
        if f.card.called and path==SESSION:
            reads_after_click.append(1)
            if len(reads_after_click)==3:
                session['actions'][0][0].update(championId=27,completed=True)
        return read(method,path,data,**kwargs)
    f.request=delayed
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True,hero_names={27:'炼金术士'}))
    assert result==('ok','客户端已锁定炼金术士') and len(reads_after_click)==3
    assert f.card.call_count==1 and not f.writes


def test_card_scans_next_candidate_only_after_unselected_readback(pair,monkeypatch):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    pick=session['actions'][0][0]
    candidates=[]
    def click(_allowed,candidate=0):
        candidates.append(candidate)
        if candidate==1:
            pick.update(championId=27,completed=False)
        return CardResult('sent','已发送一次前台点卡')
    f.card=Mock(side_effect=click)
    f.on_write=lambda:pick.update(completed=True)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True,
                          hero_names={27:'炼金术士'}))
    assert result==('ok','已选中并锁定炼金术士')
    assert candidates==[0,1]
    assert f.writes==[('POST',SESSION+'/actions/0/complete',None)]


def test_rejected_card_readback_stops_without_reclick(pair,monkeypatch):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    def click(_allowed,candidate=0):
        f.data[SESSION]=Rejected('状态已变化')
        return CardResult('sent','已发送一次前台点卡')
    f.card=Mock(side_effect=click)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True))
    assert result[0]=='unknown'
    assert f.card.call_count==1 and not f.writes


def test_coordinate_mismatch_after_sent_candidate_is_unknown_and_stops(pair,monkeypatch):
    from dadan.game.cards import CardResult
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    session.update(queueId=3270,myTeam=[dict(cellId=0,championId=0)])
    use_ambiguous_candidates(session,list(range(1,100)))
    def click(_allowed,candidate=0):
        if candidate==0:
            return CardResult('sent','已发送一次前台点卡')
        return CardResult('skip','鼠标未到达卡片位置或已被移动，未发送点击',
                          '候选 2/10，窗口 1280×720，卡片位置 538,329')
    f.card=Mock(side_effect=click)
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True))
    assert result[0]=='unknown'
    assert '先前候选已发送但未确认' in result[1]
    assert '当前候选未发送' in result[1] and '鼠标未到达' in result[1]
    assert 'queueId=3270' in result[1] and '客户端候选数=99' in result[1]
    assert clean_log(result[1])==result[1]
    assert f.card.call_count==2 and not f.writes


def test_rejected_completion_is_written_once_and_read_back(pair,monkeypatch):
    c,f=pair
    f.data[PHASE]='ChampSelect'
    session=f.data[SESSION]
    pick=session['actions'][0][0]
    pick.update(championId=27,completed=False)
    f.card=Mock(side_effect=AssertionError('a preselected champion needs no mouse input'))
    f.on_write=Mock(side_effect=Rejected('请求被拒绝'))
    monkeypatch.setattr('dadan.game.actions.time.sleep',lambda _:None)
    result=c.perform(dict(kind='pick',card_click=True,allowed=lambda:True))
    assert result[0]=='unknown'
    assert f.writes==[('POST',SESSION+'/actions/0/complete',None)]
    assert not f.card.called


def test_card_layout_and_occlusion(monkeypatch):
    from dadan.game import cards
    points=cards.card_points(1280,720)
    assert cards.card_point(1280,720)==(585,330)
    assert cards.card_point(1600,900)==(731,412)
    assert cards.card_point(1600,1000) is None
    assert len(points)==cards.CARD_CANDIDATE_COUNT==10
    assert len({x for x,_ in points})==5 and len({y for _,y in points})==2
    assert points[0]==(638,329)
    assert all(0<x<1280 and 0<y<720 for x,y in points)
    assert cards.card_points(1600,1000)==[]
    assert cards.card_points(800,450)==[]
    assert not cards.foreground_card('fake',lambda:True)
    class Api:
        def __init__(self):
            self.GetForegroundWindow=Mock(return_value=50)
            self.GetClassNameW=Mock(side_effect=self.name)
            self.GetWindowThreadProcessId=Mock(return_value=1)
            self.GetClientRect=Mock(side_effect=self.rect)
            self.ClientToScreen=Mock(return_value=True)
            self.ScreenToClient=Mock(return_value=True)
            self.WindowFromPoint=Mock(return_value=51)
            self.GetAncestor=Mock(return_value=99)
            self.GetSystemMetrics=Mock(side_effect=lambda key:{0:1920,1:1080,76:0,77:0,78:1920,79:1080}[key])
            self.SendInput=Mock(side_effect=lambda count,*_args:count)
            self.GetAsyncKeyState=Mock(return_value=0)
            self.GetCursorPos=Mock(side_effect=self.cursor)
        def name(self,hwnd,out,n):
            out.value='RCLIENT'
            return 7
        def rect(self,hwnd,r):
            r._obj.right=1280
            r._obj.bottom=720
            return True
        def cursor(self,p):
            p._obj.x,p._obj.y=cards.card_points(1280,720)[0]
            return True
    api=Api()
    monkeypatch.setattr(cards.ctypes,'WinDLL',lambda _:api)
    monkeypatch.setattr(cards,'is_admin',lambda:True)
    monkeypatch.setattr(cards.time,'sleep',lambda _:None)
    monkeypatch.setattr(local.psutil,'Process',Mock())
    monkeypatch.setattr(local,'_owned_client',lambda _:'folder')
    monkeypatch.delenv('DADAN_OFFLINE')
    assert not cards.foreground_card('folder',lambda:True)
    assert not api.SendInput.called
    api.GetAncestor.return_value=50
    assert cards.foreground_card('folder',lambda:True)
    assert [call.args[0] for call in api.SendInput.call_args_list]==[1,2]
    api.SendInput.reset_mock(side_effect=True)
    api.SendInput.side_effect=[1,1,1]
    assert not cards.foreground_card('folder',lambda:True)
    assert [call.args[0] for call in api.SendInput.call_args_list]==[1,2,1]
    api.SendInput.reset_mock(side_effect=True)
    api.SendInput.side_effect=lambda count,*_args:count
    def moved_cursor(p):
        p._obj.x=50
        p._obj.y=50
        return True
    api.GetCursorPos.side_effect=moved_cursor
    outcome=cards.foreground_card('folder',lambda:True)
    assert outcome.status=='skip' and '未到达' in outcome.message
    assert [call.args[0] for call in api.SendInput.call_args_list]==[1]


def test_champion_catalog_filters_and_sanitizes(pair):
    c,f=pair
    path=ASSET+'v1/champion-summary.json'
    f.data[path]=[
        dict(id=1,name='安妮',alias='Annie',roles=['mage','invalid']),
        dict(id=1,name='重复',alias='Dup',roles=['mage']),
        dict(id=1001,name='越界',alias='Out',roles=['mage']),
        dict(id=4,name='无分类项目',alias='Asset',roles=['unknown']),
        dict(id='5',name='非数值',alias='Bad',roles=['fighter']),
    ]
    assert c.champion_catalog()==[dict(id=1,name='安妮',alias='Annie',roles=['mage'])]
    assert f.gets.count(path)==1


def test_portrait_uses_only_local_champion_resources(pair):
    c, f = pair
    summary = ASSET + 'v1/champion-summary.json'
    default = ASSET + 'v1/champion-icons/1.png'
    preferred = ASSET + 'ASSETS/Characters/Annie/HUD/Annie_Square.png'
    f.data[summary] = [dict(id=1, name='安妮', roles=['mage'], squarePortraitPath=preferred)]
    f.data[preferred] = b'client-image'
    f.data[default] = b'fallback-image'
    assert c.champion_icon(1) == b'' and not f.gets
    assert c.snapshot()['connection_id'] == f.generation
    c.champion_catalog()
    assert c.champion_icon(1) == b'client-image' and f.gets[-1] == preferred
    f.data[preferred] = Rejected('未找到图片')
    assert c.champion_icon(1) == b'fallback-image' and f.gets[-2:] == [preferred, default]
    for path in ('https://invalid.example/1.png', '//invalid.example/1.png', 'file:///1.png',
                 ASSET+'v1/champion-icons/2.png', default+'?extra=1', default+'#fragment',
                 ASSET+'assets/characters/../icon.png', ASSET+'assets/characters/a%2fb.png'):
        f.data[summary][0]['squarePortraitPath'] = path
        c.champion_catalog()
        assert c.champion_icon(1) == b'fallback-image' and path not in f.gets
    before = len(f.gets)
    for cid in (-1, 0, 1001, '1', True, 1.0, None):
        assert c.champion_icon(cid) == b''
    assert len(f.gets) == before and not f.writes


def test_reused_session_after_account_change(pair):
    c, f = pair
    f.data[PHASE] = 'ChampSelect'
    previous = c.snapshot()
    f.data[ME]['puuid'] = 'new-account'
    action = dict(kind='pick', candidates=[2], session_id=previous['session_id'])
    assert c.perform(action)[0] == 'skip'
    assert not f.writes


def test_readback_unavailable_after_successful_write(pair):
    c, f = pair
    f.data[PHASE] = 'ChampSelect'
    f.on_write = lambda: f.data.update({SESSION: Rejected('选人结束')})
    assert c.perform(dict(kind='pick', candidates=[2]))[0] == 'unknown'
    assert len(f.writes) == 1


def test_honor_only_once_across_settlement(pair):
    c, f = pair
    phases = ['WaitingForStats', 'PreEndOfGame', 'EndOfGame']
    f.data['/lol-honor-v2/v1/ballot'] = dict(gameId=14, votePool=dict(votes=2), eligibleAllies=[
        dict(puuid='mine'), dict(puuid='a'), dict(puuid='a'), dict(puuid='b'), dict(puuid='c')])
    ids = set()
    for i, phase in enumerate(phases):
        f.data[PHASE] = phase
        ids.add(c.snapshot()['session_id'])
        assert c.perform(dict(kind='honor'))[0] == ('ok' if i == 0 else 'skip')
    assert len(ids) == 1 and [r[2]['puuid'] for r in f.writes] == ['a', 'b']


def test_honor_retries_after_definite_rejection(pair):
    c, f = pair
    f.data[PHASE] = 'EndOfGame'
    f.data['/lol-honor-v2/v1/ballot'] = dict(gameId=15, votePool=dict(votes=1), eligibleAllies=[
        dict(puuid='mine'), dict(puuid='ally')])
    f.on_write = Mock(side_effect=[Rejected('请求被拒绝'), None])

    assert c.perform(dict(kind='honor'))[0] == 'failed'
    assert c.perform(dict(kind='honor'))[0] == 'ok'
    assert c.perform(dict(kind='honor'))[0] == 'skip'
    assert len(f.writes) == 2 and f.writes[0] == f.writes[1]


def test_chat_never_private_or_previous_session(pair):
    c, f = pair
    f.data[PHASE] = 'ChampSelect'
    c.snapshot()
    f.data['/lol-chat/v1/conversations'] = [dict(type='chat', id='private')]
    assert not c.send_chat('测试')
    f.data[SESSION].update(id='second', chatDetails=dict(multiUserChatId='room'))
    assert not c.send_chat('旧会话')
    assert not c.send_chat('/command')
    assert c.send_chat('选人消息')
    assert len(f.writes) == 1 and '/room@lol-champ-select.pvp.net/' in f.writes[0][1]


@pytest.mark.parametrize('avatar_ext', ['jpg', 'png'])
def test_profile_and_assets(pair, avatar_ext):
    c, f = pair
    f.data['/lol-ranked/v1/current-ranked-stats'] = dict(queueMap=dict(RANKED_SOLO_5x5=dict(tier='GOLD', wins=3)))
    f.data['/lol-loot/v1/player-loot'] = [None, dict(type='CURRENCY', lootName='CURRENCY_champion', count=5, value=1)]
    f.data['/lol-champion-mastery/v1/local-player/champion-mastery'] = [dict(championId=i, championLevel=i) for i in range(5)]
    # The native LCU route has a dash: verified on the real client.
    f.data[ASSET + f'v1/profile-icons/7.{avatar_ext}'] = b'avatar'
    data = c.profile()
    assert data['name'] == '测试#abc' and data['avatar'] == b'avatar' and data['wallet_ip'] == 5
    assert [m['level'] for m in data['mastery_top']] == [4, 3, 2]
    assert data['solo']['wins'] == 3 and not data['flex']
    avatar_reads = [path for path in f.gets if '/profile-icons/' in path]
    assert avatar_reads[-1].endswith('.' + avatar_ext)
    assert c.profile()['avatar'] == b'avatar'
    assert [path for path in f.gets if '/profile-icons/' in path] == avatar_reads
    f.data[ASSET + 'v1/cherry-augments.json'] = [dict(id=1, nameTRA='强化', augmentSmallIconPath=ASSET + 'abc.png'),
                                              dict(id=2, augmentSmallIconPath=ASSET + '../other.png')]
    f.data[ASSET + 'abc.png'] = b'icon'
    assert c.asset_names('augment')[1] == '强化'
    assert c.asset('augment', 1) == b'icon' and not c.asset('augment', 2)
    assert f.gets.count(ASSET + 'v1/cherry-augments.json') == 1
    assert not any('..' in path for path in f.gets)


def test_native_history_detail_and_settlement(pair):
    c, f = pair
    game = dict(gameId=77, gameMode='KIWI', gameDuration=1200000,
                participantIdentities=[dict(participantId=2, player=dict(puuid='mine', gameName='我'))],
                participants=[dict(participantId=2, championId=5, spell1Id=4,
                                   stats=dict(win=False, kills='3', deaths=None, item0=2, playerAugment1=20,
                                              pentaKills=1, totalMinionsKilled=18, neutralMinionsKilled=5))])
    f.data[HISTORY.format('mine', 20)] = dict(games=dict(games=[None, {}, game]))
    f.data['/lol-match-history/v1/games/77'] = game
    assert c.raw_detail(77) is None
    f.data[PHASE] = 'EndOfGame'
    f.data['/lol-end-of-game/v1/eog-stats-block'] = dict(gameId=78, teams=[dict(
        isWinningTeam=True, players=[dict(puuid='mine', championId=11)])])
    eog, recent = c.matches()
    assert eog['win'] and eog['game_id'] == '78'
    assert recent['duration_s'] == 1200 and recent['cs'] == 23 and recent['win'] is False
    assert recent['kills'] == 3 and recent['deaths'] is None
    assert c.raw_detail('77') == game and not c.raw_detail(78)
    detail = c.detail('77')
    p = detail['players'][0]
    assert detail['my_pid'] == p['pid'] == 2 and p['name'] == '我'
    assert p['items'][0] == 2 and p['augments'][0] == 20 and p['spell1'] == 4 and p['multi'] == '五杀'
    f.data[ME]['puuid'] = 'other'
    c.snapshot()
    assert not c.detail('77') and not c.raw_detail(77) and not c.matches()
    assert not c.detail('../unsafe') and not any('unsafe' in path for path in f.gets)


def test_team_history_only_visible_current_team(pair):
    c, f = pair
    f.data[PHASE] = 'ChampSelect'
    url = HISTORY.format('ally', 2)
    assert c.history('ally', 2) is None
    f.data[url] = dict(games=dict(games=[]))
    assert c.history('ally', 2) == []
    f.data[url] = dict(games=dict(games=[dict(gameId=i) for i in range(1, 5)]))
    assert len(c.history('ally', 2)) == 2
    f.data[PHASE] = 'Lobby'
    c.snapshot()
    assert c.history('ally', 2) is None and c.raw_detail(1) is None
