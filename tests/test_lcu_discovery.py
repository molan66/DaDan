"""Synthetic process metadata only. No real process arguments or network."""
from unittest.mock import Mock
import ssl

import pytest

from dadan.game import local
from dadan.game import preflight


def test_riot_tls_keeps_certificate_and_hostname_verification():
    context = local._RiotTLS().poolmanager.connection_pool_kw['ssl_context']
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert not context.verify_flags & ssl.VERIFY_X509_STRICT
    assert context.cert_store_stats()['x509_ca'] >= 1


@pytest.mark.parametrize('phase,code', [('None',16), ('Lobby',16), ('InProgress',16), ({},14), (None,14)])
def test_portable_check_reads_only_phase_without_file(tmp_path, monkeypatch, phase, code):
    io = Mock()
    io.request.return_value = phase
    monkeypatch.setattr(local, 'Local', lambda: io)
    assert preflight.inspect_client() == code
    io.connect.assert_called_once_with()
    io.request.assert_called_once_with('GET', preflight.PHASE)
    io.close.assert_called_once_with()
    io.launch.assert_not_called()


def test_tls_failure_is_reported_without_exception_contents(monkeypatch):
    io = Mock(discovery_source='process')
    io.request.side_effect = local.Unavailable('客户端证书校验失败')
    monkeypatch.setattr(local, 'Local', lambda: io)
    assert preflight.inspect_client() == 17
    io.close.assert_called_once_with()


@pytest.mark.parametrize('args,expected', [
    (['app', '--app-port=1234', '--remoting-auth-token=test'], (1234, 'test')),
    (['app', '--app-port', '1234', '--remoting-auth-token', 'test'], (1234, 'test')),
    (['app', '"--app-port=1234"', '--remoting-auth-token="test"'], (1234, 'test')),
    (['--riotclient-app-port=1111', '--riotclient-auth-token=other', '--app-port=1234', '--remoting-auth-token=test'], (1234, 'test')),
    (['--riotclient-app-port=1111', '--riotclient-auth-token=other'], None),
    (['--app-port=65536', '--remoting-auth-token=test'], None),
    (['--app-port=0', '--remoting-auth-token=test'], None),
    (['--app-port=1234', '--app-port=2345', '--remoting-auth-token=test'], None),
    (['--app-port=1234', '--remoting-auth-token'], None),
    (['--app-port=1234', '--remoting-auth-token=bad\r\nvalue'], None),
    (['--app-port=1234', '--remoting-auth-token='], None),
    (['--app-port=1234', '--remoting-auth-token', '--unrelated'], None),
    ('--app-port=1234 --remoting-auth-token=test', None),
])
def test_exact_lcu_flags(args, expected):
    assert local._parse_connection_args(args) == expected


def test_discovery_scopes_command_reads_to_owned_installation(tmp_path, monkeypatch):
    other_user = Mock(info={'name': 'LeagueClientUx.exe'})
    unrelated = Mock(info={'name': 'Other.exe'})
    other_install = Mock(info={'name': 'LeagueClient.exe'})
    denied = Mock(info={'name': 'LeagueClient.exe'})
    owned = Mock(info={'name': 'LeagueClientUx.exe'})
    denied.cmdline.side_effect = local.psutil.AccessDenied(42)
    owned.cmdline.return_value = ['app', '--app-port=1234', '--remoting-auth-token=test']
    folders = {other_user: None, unrelated: tmp_path, other_install: tmp_path/'other',
               denied: tmp_path, owned: tmp_path}
    monkeypatch.setattr(local.psutil, 'process_iter', lambda _: iter(folders))
    monkeypatch.setattr(local, '_owned_client', folders.get)
    assert local._process_binding(tmp_path) == (owned, (1234, 'test'))
    for proc in (other_user, unrelated, other_install):
        proc.cmdline.assert_not_called()


def test_empty_file_uses_process_and_caches_until_process_exit(tmp_path, monkeypatch):
    monkeypatch.delenv('DADAN_OFFLINE', raising=False)
    monkeypatch.delenv('DADAN_GAME_DIR', raising=False)
    (tmp_path/'lockfile').touch()
    process = Mock()
    alive = [True]
    process.is_running.side_effect = lambda: alive[0]
    find = Mock(return_value=(process, (1234, 'test')))
    monkeypatch.setattr(local, '_process_binding', find)
    monkeypatch.setattr(local, '_running_folders', lambda: iter([tmp_path] if alive[0] else []))
    monkeypatch.setattr(local, '_owned_client', lambda proc: tmp_path)
    lock = Mock(side_effect=AssertionError('process should precede file'))
    monkeypatch.setattr(local, '_binding', lock)
    session = Mock()
    session.auth = None
    monkeypatch.setattr(local.requests, 'Session', lambda: session)
    io = local.Local(game_dir=tmp_path)
    io.connect()
    assert session.auth == ('riot', 'test') and session.verify == local._CA
    assert io.discovery_source == 'process' and io.generation == 1
    io.connect()
    find.assert_called_once_with(tmp_path)
    assert io.generation == 1
    alive[0] = False
    with pytest.raises(local.Unavailable):
        io.connect()
    assert session.auth is None and not io.discovery_source and io._process is None
    lock.assert_not_called()


def test_directory_mismatch_never_reads_commands(tmp_path, monkeypatch):
    monkeypatch.delenv('DADAN_OFFLINE', raising=False)
    monkeypatch.setattr(local, '_running_folders', lambda: iter([tmp_path/'elsewhere']))
    find = Mock(side_effect=AssertionError('wrong installation'))
    monkeypatch.setattr(local, '_process_binding', find)
    with pytest.raises(local.Unavailable, match='目录不匹配'):
        local.Local(game_dir=tmp_path).connect()
    find.assert_not_called()


def test_offline_never_reads_process_arguments(monkeypatch):
    monkeypatch.setenv('DADAN_OFFLINE', '1')
    find = Mock(side_effect=AssertionError('offline'))
    monkeypatch.setattr(local, '_process_binding', find)
    with pytest.raises(local.Unavailable, match='离线模式'):
        local.Local().connect()
    find.assert_not_called()
