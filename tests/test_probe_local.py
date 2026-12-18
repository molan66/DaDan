from unittest.mock import Mock, call, patch

import pytest

from tools.probe_local import LOBBY, PHASE, ReadOnly, Unavailable, check


def test_connection_failure_stops_before_any_request():
    io = Mock()
    io.connect.side_effect = Unavailable('客户端已运行，连接文件为空')
    result = check(io, check_mode=True)
    assert result['stage'] == 'connect' and result['phase'] is None
    assert io.mock_calls == [call.connect(), call.close()]


@pytest.mark.parametrize('phase,check_mode', [('Lobby', False), ('None', True),
                                             ('ChampSelect', True), ('InProgress', True)])
def test_phase_only(phase, check_mode):
    io = Mock()
    io.request.return_value = phase
    assert check(io, check_mode=check_mode) == dict(
        stage='done', phase=phase, profile_checked=False, custom_mayhem=None)
    assert io.mock_calls == [call.connect(), call.request('GET', PHASE), call.close()]


@pytest.mark.parametrize('config,expected', [
    ({'gameMode': 'KIWI', 'isCustom': True}, True),
    ({'gameMode': 'KIWI', 'isCustom': False, 'queueId': 2400}, False),
    ({'gameMode': 'ARAM', 'isCustom': True}, False),
    ({'queueId': 2400, 'isCustom': True}, None),
    ({'gameMode': 'KIWI', 'isCustom': 'true'}, None),
    (None, None),
])
def test_explicit_mode_check(config, expected):
    io = Mock()
    io.request.side_effect = ['Lobby', {'gameConfig': config, 'members': ['private-name']}]
    result = check(io, check_mode=True)
    assert io.mock_calls == [call.connect(), call.request('GET', PHASE),
                             call.request('GET', LOBBY), call.close()]
    assert result['custom_mayhem'] is expected
    assert ('error' in result) == (expected is None)
    assert 'private-name' not in str(result)


def test_unknown_phase_never_echoed():
    io = Mock()
    io.request.return_value = {'unexpected': 'private-name'}
    result = check(io, check_mode=True)
    assert result['stage'] == 'phase' and 'private-name' not in str(result)
    io.request.assert_called_once_with('GET', PHASE)


def test_probe_rejects_unrelated_reads_writes_and_local_actions():
    io = ReadOnly()
    with patch('dadan.game.local.Local.request') as transport:
        for args in [('GET', '/lol-summoner/v1/current-summoner'), ('GET', PHASE, {}),
                     ('POST', LOBBY), ('DELETE', LOBBY), ('GET', LOBBY + '/matchmaking/search')]:
            with pytest.raises(RuntimeError):
                io.request(*args)
        transport.assert_not_called()
        io.request('GET', PHASE)
        transport.assert_called_once_with('GET', PHASE)
    with pytest.raises(RuntimeError):
        io.launch()
    with pytest.raises(RuntimeError):
        io.card(lambda: True)
