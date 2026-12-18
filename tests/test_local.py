"""仅在临时目录测试持久化。授权测试仅检查路径和无效输入，不执行真实授权。"""

import json
from pathlib import Path
from threading import Event

import pytest

from dadan.local import Store, _summary, heroes, merge_heroes
from dadan.hero_sync import HeroSync
from dadan.storage import licensing


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path))


def test_catalog_is_complete_and_contains_no_bundled_images():
    rows = heroes()
    assert len(rows) == len({row['id'] for row in rows}) == 173
    assert {row['icon'] for row in rows} == {''}
    for row in rows:
        assert row['name'] and row['title']
        assert row['roles'] and set(row['roles']) <= {'射手', '法师', '战士', '刺客', '坦克', '辅助'}
        assert row['positions'] and set(row['positions']) <= {'上单', '打野', '中单', '下路', '辅助'}
        assert row['search'].islower()
        assert all(x in row['search'] for x in [row['name'], row['title'], *row['positions']])


def test_catalog_search_and_copy_isolation():
    catalog = {row['id']: row for row in heroes()}
    assert all(q in catalog[157]['search'] for q in ('亚索', '疾风剑豪', 'yasuo', 'jfjh', '风男', '中单'))
    assert all(q in catalog[64]['search'] for q in ('盲僧', 'liqing', 'leesin', '瞎子', 'jungle'))
    assert 'adc' in catalog[222]['search']
    catalog[1]['roles'].clear()
    catalog[1]['positions'].clear()
    assert heroes()[0]['roles'] and heroes()[0]['positions']


def test_client_catalog_refresh_preserves_offline_curation():
    base=[dict(id=1,name='旧名',title='旧别名',roles=['法师'],positions=['中单'],
               search='旧名 jiu ming',icon='file:///local/1.png'),
          dict(id=2,name='离线英雄',title='离线称号',roles=['坦克'],positions=['上单'],
               search='离线英雄 lx',icon='file:///local/2.png')]
    remote=[dict(id=1,name='新名',alias='NewName',roles=['mage']),
            dict(id=3,name='新英雄',alias='NewHero',roles=['marksman']),
            dict(id=4,name='非英雄条目',alias='Asset',roles=['unknown']),
            dict(id=5,name='无分类条目',alias='Unknown',roles=None)]
    merged=merge_heroes(remote,base)
    assert [row['id'] for row in merged]==[1,2,3]
    updated=merged[0]
    assert updated['name']=='新名' and updated['title']=='旧别名'
    assert updated['icon']=='file:///local/1.png' and updated['positions']==['中单']
    assert all(term in updated['search'] for term in ('旧名','新名','newname','zhongdan'))
    assert merged[1]['name']=='离线英雄' and merged[1]['icon']=='file:///local/2.png'
    assert merged[2]['name']=='新英雄' and merged[2]['icon']=='' and merged[2]['roles']==['射手']


def test_connected_catalog_refresh_and_failure_backoff(tmp_path):
    class Signal:
        def __init__(self): self.count=0
        def emit(self): self.count+=1

    class Client:
        def __init__(self): self.calls=0; self.fail=False
        def snapshot(self): return {'connected':True,'account_id':'account'}
        def champion_icon(self, cid): return b''
        def champion_catalog(self):
            self.calls+=1
            if self.fail: raise RuntimeError('offline')
            return [dict(id=1,name='更新名字',alias='NewName',roles=['mage'])]

    class Data:
        done=Event()
        def __init__(self,client): self.client=client
        def get(self,_paths): return self.client
        def submit(self,work,callback):
            try: result=work()
            except Exception as error: return callback(None,type(error).__name__)
            callback(result,None)

    class Bridge:
        demo=False; closing=False; paths=('game','launcher')
        settings={'preferred_champions':[]}; heroIcons={}
        snapshot={'account_id':'account','connected':True}
        def __init__(self):
            self._heroes=[dict(id=1,name='旧名',title='称号',roles=['法师'],positions=['中单'],
                               search='旧名 old',icon='file:///local/1.png')]
            self.lookup={1:self._heroes[0]}; self.heroesChanged=Signal(); self.messages=[]
            self.client=Client(); self.portraits=Data(self.client)
            self.store=Store(tmp_path)
        @property
        def heroes(self): return self._heroes
        def log(self,message,*_args): self.messages.append(message)
        def publish(self,**_values): pass

    bridge=Bridge()
    sync=HeroSync(bridge)
    sync.update()
    assert bridge._heroes[0]['name']=='更新名字'
    assert bridge._heroes[0]['icon']=='file:///local/1.png'
    assert bridge.lookup[1]['name']=='更新名字' and bridge.heroesChanged.count==1

    sync.disconnect()
    bridge.snapshot={'account_id':'account','connected':True}
    bridge.client.fail=True
    sync.update()
    sync.update()
    assert bridge.client.calls==2
    assert sync.connection==('account',None)
    assert bridge.messages[-1]=='客户端英雄目录暂时无法更新，稍后自动重试'


def test_initial_settings_and_round_trip(tmp_path):
    db = Store(tmp_path / 'v8')
    prefs = db.load()
    assert prefs['theme'] == 'dark' and prefs['glass'] and not prefs['reduced_motion']
    assert prefs['lol_launch_to_overlay_delay'] == 5
    assert not prefs['agreement_accepted'] and not prefs['auto_start_on_connect']
    assert prefs['game_dir'] == prefs['launcher'] == ''
    prefs.update(theme='system', glass=False, reduced_motion=True, agreement_accepted=True,
                 game_dir=r'D:\游戏', launcher=r'D:\游戏平台\启动器.exe',
                 preferred_champions=[157, 64], auto_accept_delay=0, team_power_fetch_count=50)
    db.save(prefs)
    assert Store(db.root).load() == prefs
    assert not (tmp_path / 'LOLScript').exists()


def test_launcher_search_includes_supported_drive_letters_and_tencent_layouts(monkeypatch):
    from dadan.game import local
    monkeypatch.setattr(local, '_local', lambda _path: True)
    roots = set(local._locations(None, ()))
    assert Path('E:/WeGame/WeGameApps/英雄联盟（含经典模式）') in roots
    assert Path('H:/Riot Games/League of Legends') in roots


def test_migration_whitelist_read_only_and_one_time(tmp_path):
    old = tmp_path / 'LOLScript' / 'settings.json'
    old.parent.mkdir()
    before = json.dumps(dict(auto_accept=False, auto_queue_delay='12', auto_honor=False,
                             preferred_champions=[157, '64', 157], agreement_accepted=True,
                             theme='light', launcher='ignore', game_dir='ignore', obsolete=42))
    old.write_text(before, encoding='utf-8')
    db = Store(tmp_path / 'v8')
    first = db.load()
    assert old.read_text(encoding='utf-8') == before
    assert not first['auto_accept'] and first['auto_queue_delay'] == 12 and not first['auto_honor']
    assert first['preferred_champions'] == [157, 64]
    assert first['theme'] == 'dark' and not first['agreement_accepted']
    assert not first['launcher'] and not first['game_dir'] and 'obsolete' not in first
    old.write_text('{}', encoding='utf-8')
    assert Store(db.root).load() == first
    with pytest.raises(ValueError):
        Store(old.parent)


def test_recovery_never_rewrites_old_settings(tmp_path):
    old = tmp_path / 'LOLScript' / 'settings.json'
    old.parent.mkdir()
    old.write_bytes(b'{')
    db = Store(tmp_path / 'v8')
    defaults = db.load()
    assert old.read_bytes() == b'{' and list(old.parent.iterdir()) == [old]
    old.write_bytes(b'{"auto_honor":false}')
    db.path.write_bytes(b'[1]')
    assert db.load() == defaults
    assert db.path.with_suffix('.json.broken').read_bytes() == b'[1]'
    assert db.load() == defaults


def test_invalid_fields_and_boundaries(tmp_path):
    db = Store(tmp_path / 'v8')
    db.save(dict(theme='blue', auto_queue='false', auto_accept_delay=-1, auto_queue_delay=456,
                 auto_play_again_delay=True, auto_start_on_connect_delay=160,
                 lol_launch_to_overlay_delay=160, team_power_fetch_count=26,
                 auto_start_on_connect='true', agreement_accepted=1, launcher='bad\0', game_dir=[],
                 preferred_champions=[157, '157', -1, {}, 0, True, 1.2, 1001, '4', '2.3', None],
                 unknown=42))
    result = db.load()
    assert result['theme'] == 'dark' and 'unknown' not in result
    assert not result['agreement_accepted'] and not result['auto_start_on_connect']
    assert not result['auto_queue'] and result['auto_queue_delay'] == 30
    assert result['auto_accept_delay'] == 0 and result['auto_play_again_delay'] == 2
    assert result['auto_start_on_connect_delay'] == 120
    assert result['lol_launch_to_overlay_delay'] == 120 and result['team_power_fetch_count'] == 25
    assert result['preferred_champions'] == [157, 4]
    assert result['launcher'] == result['game_dir'] == ''


def test_home_shortcuts_defaults_persist_and_can_be_cleared(tmp_path):
    db = Store(tmp_path / 'v8')
    defaults = ['auto_queue', 'auto_accept', 'auto_select_champion',
                'auto_pick_champion', 'auto_preinput_champion', 'team_power_panel']
    assert db.load()['home_shortcuts'] == defaults
    prefs = db.load()
    prefs['home_shortcuts'] = ['foreground_card_click', 'auto_queue', 'auto_accept']
    db.save(prefs)
    assert Store(db.root).load()['home_shortcuts'] == prefs['home_shortcuts']
    prefs['home_shortcuts'] = []
    db.save(prefs)
    assert Store(db.root).load()['home_shortcuts'] == []


def test_home_shortcuts_are_sanitized_without_a_count_limit(tmp_path):
    db = Store(tmp_path / 'v8')
    choices = ['auto_queue', 'auto_accept', 'auto_play_again', 'auto_start_on_connect',
               'auto_select_champion', 'auto_pick_champion', 'auto_preinput_champion',
               'auto_pick_click_fallback', 'auto_honor', 'lol_launch_to_overlay',
               'team_power_panel', 'team_power_post_chat', 'foreground_card_click']
    db.save({'home_shortcuts': ['auto_accept', 'unknown', 3, 'auto_accept', *choices]})
    assert db.load()['home_shortcuts'] == ['auto_accept', *[x for x in choices if x != 'auto_accept']]
    db.path.write_text('{"home_shortcuts": "auto_queue"}', encoding='utf-8')
    assert db.load()['home_shortcuts'] == [
        'auto_queue', 'auto_accept', 'auto_select_champion', 'auto_pick_champion',
        'auto_preinput_champion', 'team_power_panel']
    db.path.write_text('{"home_shortcuts": [false, null, {}, "auto_honor", "auto_honor", "theme"]}', encoding='utf-8')
    assert db.load()['home_shortcuts'] == ['auto_honor']


def test_home_shortcuts_migration_uses_new_defaults(tmp_path):
    old = tmp_path / 'LOLScript' / 'settings.json'
    old.parent.mkdir()
    old.write_text('{"home_shortcuts": ["foreground_card_click"]}', encoding='utf-8')
    prefs = Store(tmp_path / 'v8').load()
    assert prefs['home_shortcuts'] == [
        'auto_queue', 'auto_accept', 'auto_select_champion', 'auto_pick_champion',
        'auto_preinput_champion', 'team_power_panel']


@pytest.mark.parametrize('operation', ['fsync', 'replace'])
def test_atomic_save_failure_keeps_previous_file(tmp_path, monkeypatch, operation):
    db = Store(tmp_path / 'v8')
    original = db.load()

    def fail(*args):
        raise OSError('test write failure')

    monkeypatch.setattr('dadan.storage.store.os.' + operation, fail)
    with pytest.raises(OSError):
        db.save(dict(original, theme='light'))
    assert db.load() == original
    assert list(db.root.iterdir()) == [db.path]


def test_cache_scans_and_removes_only_allowed_files(tmp_path):
    db = Store(tmp_path / 'v8')
    assert all(item == {'count': 0, 'bytes': 0} for item in db.scan().values())
    assert not db.root.exists()
    preferences = db.load()
    deletable = ['cache/icons/202.PNG', 'cache/avatars/x.jpg', 'cache/data/hero.json',
                 'cache/recent/01.json', 'logs/app.log', 'logs/app.log.1']
    untouched = ['cache/icons/info.txt', 'cache/icons/nested/img.png', 'cache/icons/photo.png.txt',
                 'cache/recent/other.db', 'logs/notes.txt', 'cache/unknown/file.png', 'assets/heroes/1.png']
    for name in deletable + untouched:
        path = db.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'1234')
    before = db.scan()
    assert set(before) == {'icons', 'avatars', 'heroes', 'data', 'logs', 'recent'}
    assert before['logs'] == {'count': 2, 'bytes': 8}
    assert sum(v['count'] for v in before.values()) == 6
    assert db.clean(['icons', 'icons', '../', 'unknown']) == {'count': 1, 'bytes': 4, 'failed': 0}
    assert db.scan()['avatars'] == before['avatars']
    assert db.clean(list(before)) == {'count': 5, 'bytes': 20, 'failed': 0}
    assert all((db.root / name).is_file() for name in untouched)
    assert all(not (db.root / name).exists() for name in deletable)
    assert db.load() == preferences


def test_cache_does_not_follow_directory_redirect(tmp_path, monkeypatch):
    db = Store(tmp_path / 'v8')
    icon = db.root / 'cache/icons/example.png'
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b'test')
    monkeypatch.setattr(Path, 'is_junction', lambda path: path == db.root / 'cache')
    assert db.scan()['icons']['count'] == 0
    assert db.clean(['icons'])['count'] == 0
    assert icon.read_bytes() == b'test'


def test_cache_counts_only_successful_removals(tmp_path, monkeypatch):
    db = Store(tmp_path / 'v8')
    logs = db.root / 'logs'
    logs.mkdir(parents=True)
    active = logs / 'app.log'
    active.write_bytes(b'active')
    (logs / 'app.log.1').write_bytes(b'old')
    unlink = Path.unlink

    def guarded(path, *args, **kwargs):
        if path == active:
            raise PermissionError('open')
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'unlink', guarded)
    assert db.clean(['logs']) == {'count': 1, 'bytes': 3, 'failed': 1}
    assert db.scan()['logs'] == {'count': 1, 'bytes': 6}


def test_trial_clock_and_expiry_in_isolated_store(tmp_path,monkeypatch):
    import time
    paths=[str(tmp_path/f'trial{i}.json') for i in range(3)]
    monkeypatch.setattr(licensing,'_trial_paths',lambda:paths)
    start=time.time()+3600
    assert licensing.trial_state(start)==(True,7,start)
    assert licensing.trial_state(start+6.5*86400)==(True,0.5,start)
    assert not licensing.trial_state(start+7*86400)[0]
    assert not licensing.trial_state(start-86400)[0]


def test_trial_fails_closed_when_initial_record_cannot_be_saved(tmp_path,monkeypatch):
    paths=[str(tmp_path/f'trial{i}.json') for i in range(3)]
    monkeypatch.setattr(licensing,'_trial_paths',lambda:paths)
    monkeypatch.setattr(licensing,'_write_trial',lambda *_args,**_kwargs:False)

    state=licensing._trial_or_locked('test-machine',True,'未激活')
    assert not state.usable and not state.trial
    assert state.reason=='无法保存试用状态，请检查磁盘空间和文件夹权限后重试。'
    assert not any(Path(path).exists() for path in paths)


def test_offline_format_rejects_invalid_input_without_io(tmp_path):
    assert Path(licensing.state_path()).parent == tmp_path / 'LOLScript'
    assert licensing.TRIAL_DAYS == 7
    with pytest.raises(licensing.LicenseError):
        licensing.verify_code('非法输入')
    locked = licensing.LicenseStatus(False, '未激活')
    assert _summary(locked) == dict(ok=False, trial=False, status='未激活',
                                    machine='', days=0, expiry='')
    assert not (tmp_path / 'LOLScript').exists()
