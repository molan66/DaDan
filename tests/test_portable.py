from pathlib import Path
from unittest.mock import Mock

import pytest

from dadan.game import local, preflight
from tools import package_release as release
from tools.build_identity import fingerprint


def test_check_client_metadata_only(tmp_path, monkeypatch):
    folders=[]
    monkeypatch.setattr(local, '_running_folders', lambda: iter(folders))
    forbidden=Mock(side_effect=AssertionError('unexpected I/O'))
    for obj, key in [(local,'_binding'), (local.requests,'Session'), (local.Local,'launch')]:
        monkeypatch.setattr(obj,key,forbidden)
    assert preflight.metadata_status()==10
    folders.extend([tmp_path,tmp_path])
    assert preflight.metadata_status()==11
    path=tmp_path/'lockfile'
    path.touch()
    assert preflight.metadata_status()==12
    path.write_bytes(b'not a valid file')
    with monkeypatch.context() as guard:
        guard.setattr(Path,'open',forbidden)
        assert preflight.metadata_status()==13
    folders.append(tmp_path/'another')
    assert preflight.metadata_status()==15
    forbidden.assert_not_called()


def test_preflight_reports_access_problem(monkeypatch):
    monkeypatch.setattr(local,'_running_folders',Mock(side_effect=PermissionError('private')))
    assert preflight.metadata_status()==14


def test_check_client_exits_before_desktop(monkeypatch):
    import main
    monkeypatch.setattr(main.sys,'argv',['app','--check-client'])
    monkeypatch.setattr(main,'create_app',Mock(side_effect=AssertionError('unexpected desktop')))
    monkeypatch.setattr(preflight,'inspect_client',lambda:12)
    assert main.run()==12


def test_cmd_knows_all_results():
    body=dict(release.launchers())['连接自检.cmd']
    assert '--check-client' in body
    for code,msg in preflight.MESSAGES.items():
        assert f'=="{code}"' in body and msg in body


def test_packing_does_not_overwrite_existing_release(tmp_path,monkeypatch):
    monkeypatch.setattr(release,'validate',lambda dist:None)
    old=tmp_path/release.VERSION
    old.mkdir()
    sentinel=old/'Dadan8-source.zip'
    sentinel.write_bytes(b'old')
    with pytest.raises(FileExistsError):
        release.pack(tmp_path, tmp_path)
    assert sentinel.read_bytes()==b'old'


def test_incomplete_release_not_published(tmp_path,monkeypatch):
    monkeypatch.setattr(release,'validate',lambda dist:None)
    monkeypatch.setattr(release,'write_archives',Mock(side_effect=OSError('disk full')))
    with pytest.raises(OSError):
        release.pack(tmp_path,tmp_path)
    assert not (tmp_path/release.VERSION).exists()


def test_build_identity_covers_code_and_assets(tmp_path):
    files=['Dadan.spec','main.py','requirements.txt','tools/build_identity.py',
           'dadan/game/riotgames.pem','dadan/runtime.py',*release.HERO_FILES,'ui/Main.qml']
    for name in files:
        path=tmp_path/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b'original')
    initial=fingerprint(tmp_path)
    (tmp_path/'assets/heroes/1.png').write_bytes(b'not a release resource')
    assert fingerprint(tmp_path)==initial
    for name in files:
        (tmp_path/name).write_bytes(b'changed')
        assert fingerprint(tmp_path)!=initial
        (tmp_path/name).write_bytes(b'original')


def test_only_text_catalogue_is_distributed():
    assets = {p.relative_to(release.ROOT).as_posix() for p in release.source_files()
              if p.is_relative_to(release.ROOT / 'assets')}
    assert assets == {'assets/heroes/aliases.json', 'assets/heroes/index.json'}
