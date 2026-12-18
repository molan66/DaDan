"""Real Qt event loop and worker threads. All external boundaries are fakes."""
import logging
from logging.handlers import RotatingFileHandler
from threading import Event, current_thread
from time import monotonic, time
from uuid import uuid4

import pytest
from PySide6.QtCore import QCoreApplication, QBuffer, QIODevice, QLockFile
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from dadan.bridge import Bridge
from dadan.diagnostics import clean_cache
from dadan.presentation import tint_mask
from dadan.local import Store
from main import single_instance


def wait(condition,seconds=2):
    until=monotonic()+seconds
    while not condition() and monotonic()<until:
        QTest.qWait(6)
    assert condition()


@pytest.fixture(scope='module')
def app():
    return QCoreApplication.instance() or QCoreApplication([])


def state(phase='Lobby',uid='alpha',**fields):
    return dict(connected=True,account_id=uid,session_id=phase+'-1',phase=phase,**fields)


@pytest.fixture
def desktop(app,monkeypatch,tmp_path):
    monkeypatch.setenv('APPDATA',str(tmp_path/'legacy'))
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    monkeypatch.setenv('DADAN_OFFLINE','1')
    actions=[]
    class Fake:
        current=state()
        def __init__(self,**kwargs): pass
        def close(self): pass
        def snapshot(self): return self.current.copy()
        def perform(self,a):
            assert current_thread().name=='control'
            actions.append(a['kind'])
            return 'ok','已完成 '+a['kind']
        def profile(self): return {'game_name':self.current['account_id']}
        def matches(self): return [{'game_id':100,'win':True}]
        def champion_catalog(self):
            return [dict(id=1, name='安妮', alias='Annie', roles=['mage'])]
        def champion_icon(self, cid): return b''
    monkeypatch.setattr('dadan.client.Client',Fake)
    monkeypatch.setattr('dadan.bridge.check_license',lambda:dict(ok=True,status='测试',expiry='永久'))
    monkeypatch.setattr('dadan.bridge.activate',lambda code:dict(ok=False,status='无效'))
    b=Bridge(tmp_path/'new')
    b.change('agreement_accepted',True)
    wait(lambda:b.licenseInfo['ok'])
    b.runtime.timer.stop()
    yield b,Fake,actions
    b.close()
    assert not any(l.thread.is_alive() for l in (b.data,b.details,b.control,b.disk,b.ratings,b.portraits))


def test_desktop_cycle(desktop):
    b,c,actions=desktop
    b.change('auto_queue_delay',0)
    b.send('start',0)
    b.runtime.pulse()
    wait(lambda:len(actions)>0 and b.matches and b.live['notice']=='匹配成功')
    assert b.profile['name']=='alpha'
    b.runtime.update(c.current)
    b.runtime.update(state('Matchmaking'))
    b.send('stop',0)
    wait(lambda:len(actions)==2)
    assert actions==['queue','cancel_queue']
    assert not b.live['running']


def test_temporary_disconnect_account_switch(desktop):
    b,c,actions=desktop
    b.change('auto_start_on_connect',True)
    b.change('auto_start_on_connect_delay',0)
    b.runtime.update(c.current)
    wait(lambda:b.profile)
    assert b.live['running']
    b.runtime.update(dict(connected=False,phase='None'))
    assert not b.profile and not b.matches
    c.current=state(uid='beta')
    b.runtime.update(c.current)
    wait(lambda:b.profile)
    assert b.profile['name']=='beta' and not b.live['running'] and not actions


def test_manual_stop_survives_reconnect(desktop):
    b,c,actions=desktop
    b.change('auto_start_on_connect',True)
    b.change('auto_start_on_connect_delay',0)
    b.change('auto_queue',False)
    b.runtime.update(c.current)
    assert b.live['running']
    b.runtime.stop()
    for _ in range(3):
        b.runtime.update(dict(connected=False,phase='None'))
        b.runtime.update(c.current)
        assert not b.live['running'] and b.runtime.autostart is None
    b.runtime.start()
    assert b.live['running'] and not actions


def test_script_start_requests_collapse_to_mini(desktop):
    b,_,_=desktop
    requested=[]
    b.windowRequested.connect(requested.append)
    b.runtime.start()
    assert b.live['running']
    assert requested==['collapse']


def test_connection_collapse_uses_delay_and_is_independent_of_auto_start(desktop,monkeypatch):
    b,c,_=desktop
    now=[100.0]
    monkeypatch.setattr('dadan.runtime.monotonic',lambda:now[0])
    monkeypatch.setattr(b.queries,'update',lambda _previous:None)
    monkeypatch.setattr(b.queries,'clear',lambda:None)
    b.change('auto_start_on_connect',False)
    b.change('lol_launch_to_overlay',True)
    b.change('lol_launch_to_overlay_delay',5)
    wait(lambda:b.saved['lol_launch_to_overlay_delay']==5)
    requested=[]
    b.windowRequested.connect(requested.append)
    b.runtime.update(c.current)
    assert b.runtime.overlay_at==105 and not requested and not b.live['running']
    now[0]=105
    b.runtime.update(c.current)
    assert requested==['collapse'] and b.runtime.overlay_at is None
    b.runtime.update(c.current)
    assert requested==['collapse']


def test_opening_main_cancels_pending_connection_collapse(desktop,monkeypatch):
    b,c,_=desktop
    now=[100.0]
    monkeypatch.setattr('dadan.runtime.monotonic',lambda:now[0])
    monkeypatch.setattr(b.queries,'update',lambda _previous:None)
    monkeypatch.setattr(b.queries,'clear',lambda:None)
    b.publish(settings={**b.settings,'lol_launch_to_overlay':True,'lol_launch_to_overlay_delay':5})
    requested=[]
    b.windowRequested.connect(requested.append)
    b.runtime.update(c.current)
    assert b.runtime.overlay_at==105
    b.runtime.cancel_overlay()
    now[0]=105
    b.runtime.update(c.current)
    assert not requested and b.runtime.overlay_at is None


def test_returning_to_handled_account_cancels_other_account_countdown(desktop):
    b,_,_=desktop
    b.publish(settings={**b.settings,'lol_launch_to_overlay':True,'lol_launch_to_overlay_delay':5})
    requested=[]
    b.windowRequested.connect(requested.append)
    runtime=b.runtime

    runtime.update_overlay(state(uid='alpha'),100)
    runtime.update_overlay(state(uid='alpha'),105)
    assert requested==['collapse'] and runtime.overlay_handled_account=='alpha'

    runtime.update_overlay(state(uid='beta'),106)
    assert runtime.overlay_at==111
    runtime.update_overlay(state(uid='alpha'),107)
    assert runtime.overlay_account=='alpha' and runtime.overlay_at is None
    runtime.update_overlay(state(uid='alpha'),111)
    assert requested==['collapse']


def test_cancel_stale_work(desktop):
    b,c,actions=desktop
    hold=Event()
    b.control.submit(lambda:hold.wait(1),lambda *_:None)
    b.change('auto_queue_delay',0)
    b.runtime.start()
    b.runtime.update(c.current)
    b.runtime.stop()
    completion=[]
    b.control.submit(lambda:True,lambda *_:completion.append(1))
    hold.set()
    wait(lambda:completion)
    assert not actions


def test_settings_change_before_queue_dispatch_allows_rescheduling(desktop):
    b,c,actions=desktop
    hold=Event()
    b.control.submit(lambda:hold.wait(1),lambda *_:None)
    b.change('auto_queue_delay',0)
    b.runtime.start()
    b.runtime.update(c.current)
    b.change('theme','light')
    hold.set()
    wait(lambda:b.logs[-1]['text']=='设置已更改，操作取消')
    assert not actions

    b.runtime.update(c.current)
    wait(lambda:actions==['queue'])
    b.runtime.update(c.current)
    assert actions==['queue']


def test_cancelled_preinput_never_executes(desktop):
    b,c,actions=desktop
    hold=Event()
    b.control.submit(lambda:hold.wait(1),lambda *_:None)
    b.runtime.start()
    c.current=state('ChampSelect',current=5,bench=[68,81],locked=True)
    b.runtime.update(c.current)
    b.send('bench',68)
    b.send('bench',68)
    hold.set()
    wait(lambda:b.logs[-1]['text']=='预输入已更改')
    assert not actions and b.live['preinput']==0


def test_latest_response_wins_before_dispatch(desktop):
    b,c,actions=desktop
    hold=Event()
    b.control.submit(lambda:hold.wait(1),lambda *_:None)
    b.change('auto_accept_delay',0)
    b.runtime.start()
    c.current=state('ReadyCheck',ready_response='None')
    b.runtime.update(c.current)
    b.send('decline',0)
    hold.set()
    wait(lambda:'decline' in actions)
    assert actions==['decline'] and b.live['paused']
    wait(lambda:b.saved['auto_queue'] is False)
    assert b.settings['auto_queue'] is False


def test_native_refusal_disables_saved_auto_queue(desktop):
    b,c,_=desktop
    b.runtime.start()
    b.change('auto_queue',True)
    c.current=state('ReadyCheck',ready_response='Declined',ready_state='InProgress')
    b.runtime.update(c.current)
    wait(lambda:b.saved['auto_queue'] is False)
    assert b.settings['auto_queue'] is False and b.live['paused']


def test_ready_response_can_be_reversed_while_check_is_open(desktop):
    b,c,actions=desktop
    b.runtime.start()
    c.current=state('ReadyCheck',ready_response='Accepted',ready_state='InProgress')
    b.runtime.update(c.current)
    b.send('decline',0)
    wait(lambda:actions==['decline'])
    c.current=state('ReadyCheck',ready_response='Declined',ready_state='InProgress')
    b.runtime.update(c.current)
    b.send('accept',0)
    wait(lambda:actions==['decline','accept'])
    wait(lambda:not b.live['paused'])
    assert not b.live['paused'] and b.settings['auto_queue'] is False


def test_stop_all_finishes_after_grace_period(desktop):
    b,c,actions=desktop
    b.runtime.start()
    b.send('stopAll',0)
    b.send('stopAll',0)
    assert b.live['stopping']
    wait(lambda:not b.live['stopping'],4)
    assert actions==['quit'] and not b.live['running']


def test_licence_expired_while_running(desktop,monkeypatch):
    b,c,actions=desktop
    b.runtime.start()
    b.valid_until=time()-1
    monkeypatch.setattr('dadan.bridge.check_license',lambda:dict(ok=False,status='已过期'))
    b.runtime.pulse()
    wait(lambda:b.licenseInfo['status']=='已过期')
    b.runtime.start()
    assert not b.live['running'] and not actions and b.page==3


def test_setting_rollback(desktop,monkeypatch):
    b,c,actions=desktop
    def fail(*args): raise OSError('disk')
    monkeypatch.setattr(b.store,'save',fail)
    b.change('theme','light')
    wait(lambda:b.settings['theme']=='dark')
    assert b.logs[-1]['level']=='error'


def test_home_shortcut_command_persists_only_the_shortcut_list(desktop):
    b,_,_=desktop
    before_switches={key:value for key,value in b.settings.items() if key in (
        'auto_queue','auto_accept','auto_play_again','auto_start_on_connect',
        'auto_select_champion','auto_pick_champion','auto_preinput_champion',
        'auto_pick_click_fallback','auto_honor','lol_launch_to_overlay',
        'team_power_panel','team_power_post_chat','foreground_card_click')}
    b.send('set',dict(key='home_shortcuts',value=['foreground_card_click','auto_queue','auto_queue']))
    wait(lambda:b.saved['home_shortcuts']==['foreground_card_click','auto_queue'])
    assert b.store.load()['home_shortcuts']==['foreground_card_click','auto_queue']
    assert {key:b.settings[key] for key in before_switches}==before_switches
    b.send('set',dict(key='home_shortcuts',value=[]))
    wait(lambda:b.saved['home_shortcuts']==[])
    assert b.store.load()['home_shortcuts']==[]
    assert {key:b.settings[key] for key in before_switches}==before_switches


def test_auto_select_requests_elevation_and_rolls_back_on_uac_cancel(desktop,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    b,_,_=desktop
    monkeypatch.setattr('dadan.bridge.is_admin',lambda:False)
    monkeypatch.setattr(QMessageBox,'question',lambda *_args,**_kwargs:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr('dadan.bridge.restart_elevated',lambda:False)
    b.change('auto_select_champion',True)
    assert b.elevation_pending
    wait(lambda:not b.elevation_pending and b.saved['auto_select_champion'] is False)
    assert b.settings['auto_select_champion'] is False
    assert b.store.load()['auto_select_champion'] is False
    assert b.logs[-1]['text']=='UAC 已取消或提权启动失败，已关闭自动选英雄'


def test_auto_select_does_not_restart_while_script_runs(desktop,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    b,_,_=desktop
    b.runtime.start()
    monkeypatch.setattr('dadan.bridge.is_admin',lambda:False)
    monkeypatch.setattr(QMessageBox,'question',lambda *_args,**_kwargs:pytest.fail('unexpected prompt'))
    monkeypatch.setattr('dadan.bridge.restart_elevated',lambda:pytest.fail('unexpected restart'))
    b.change('auto_select_champion',True)
    assert not b.elevation_pending and b.settings['auto_select_champion'] is False
    assert b.live['running']
    b.runtime.stop()


def test_auto_start_cannot_run_inside_elevation_prompt(desktop,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    b,_,_=desktop
    monkeypatch.setattr('dadan.bridge.is_admin',lambda:False)
    def question(*_args,**_kwargs):
        assert b.elevation_pending
        b.runtime.start(automatic=True)
        assert not b.live['running']
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox,'question',question)
    b.change('auto_select_champion',True)
    assert not b.elevation_pending and not b.settings['auto_select_champion']


def test_uac_cancel_stays_disabled_when_restore_and_next_save_both_fail(desktop,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    b,_,_=desktop
    save=b.store.save
    attempts=[]
    def fail_after_enable(settings):
        attempts.append(settings.copy())
        if len(attempts)>1:
            raise OSError('simulated disk failure')
        save(settings)
    monkeypatch.setattr(b.store,'save',fail_after_enable)
    monkeypatch.setattr('dadan.bridge.is_admin',lambda:False)
    monkeypatch.setattr(QMessageBox,'question',lambda *_args,**_kwargs:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr('dadan.bridge.restart_elevated',lambda:False)
    b.change('auto_select_champion',True)
    wait(lambda:not b.elevation_pending)
    assert not b.settings['auto_select_champion'] and not b.saved['auto_select_champion']
    b.change('theme','light')
    wait(lambda:b.settings['theme']=='dark')
    assert not b.settings['auto_select_champion'] and len(attempts)==3


def test_exit_flushes_rapid_saves(desktop):
    b,c,actions=desktop
    for i in range(150):
        b.change('preferred_champions',[i+1])
    b.close()
    assert b.store.load()['preferred_champions']==[150]


def test_log_cleanup_reopens_file(tmp_path):
    store=Store(tmp_path)
    path=tmp_path/'logs'/'desktop.log'
    path.parent.mkdir()
    log=logging.getLogger()
    handler=RotatingFileHandler(path,encoding='utf8',delay=True)
    log.addHandler(handler)
    try:
        log.warning('first')
        assert clean_cache(store,['logs'])['count']==1 and not path.exists()
        log.warning('second')
        assert path.read_text(encoding='utf8').strip()=='second'
    finally:
        log.removeHandler(handler)
        handler.close()


def test_single_instance_wake(app,tmp_path):
    key='DadanTest'+uuid4().hex
    server=single_instance(app,tmp_path,key)
    try:
        assert single_instance(app,tmp_path,key) is None
        wait(server.hasPendingConnections)
        server.nextPendingConnection().deleteLater()
    finally:
        server.close()
        server.instance_lock.unlock()


def test_elevated_instance_waits_for_old_lock(app,tmp_path):
    from threading import Timer
    key='DadanHandoff'+uuid4().hex
    lock=QLockFile(str(tmp_path/'desktop.lock'))
    lock.setStaleLockTime(0)
    assert lock.tryLock(0)
    Timer(.1,lock.unlock).start()
    server=single_instance(app,tmp_path,key,wait_for_handoff=True)
    try:
        assert server.isListening()
    finally:
        server.close()
        server.instance_lock.unlock()


def test_augment_preserves_alpha_and_colored_art():
    def png(color):
        image=QImage(8,8,QImage.Format_ARGB32)
        image.fill(color)
        buf=QBuffer()
        buf.open(QIODevice.WriteOnly)
        assert image.save(buf,'PNG')
        return bytes(buf.data())
    mask=png(0x80ffffff)
    tinted=QImage.fromData(tint_mask(mask,'kGold')).pixelColor(0,0)
    assert tinted.alpha()==128 and tinted.red()>tinted.blue()
    colored=png(0xff0011ff)
    assert tint_mask(colored,'kGold')==colored
    assert tint_mask(mask,'unknown')==mask

def test_block_all_entry_points_while_unlicensed(desktop, monkeypatch):
    b,c,actions=desktop
    b.valid_until=None
    b.publish(licenseInfo=dict(ok=False,trial=False,status='到期'))
    windows=[]
    sections=[]
    b.windowRequested.connect(windows.append)
    b.sectionRequested.connect(sections.append)
    b.change('auto_start_on_connect',True)
    b.change('auto_start_on_connect_delay',0)
    b.change('lol_launch_to_overlay',True)
    b.change('lol_launch_to_overlay_delay',0)
    b.runtime.update(c.current)
    assert not b.live['running'] and not b.runtime.autostart and not windows
    b.send('start',0)
    assert windows==['showMain'] and sections==[4] and b.page==3
    # Even stale success text is not a permit.
    b.publish(licenseInfo=dict(ok=True,trial=False,status='已激活',expiry='永久'))
    b.runtime.start(True)
    b.send('resume',0)
    assert not actions and not b.live['running']


def test_late_queue_and_chat_do_not_escape_expiry(desktop,monkeypatch):
    b,c,actions=desktop
    hold=Event()
    b.control.submit(lambda:hold.wait(2),lambda *_:None)
    b.change('auto_queue_delay',0)
    b.change('team_power_panel',True)
    b.change('team_power_post_chat',True)
    b.runtime.start()
    b.runtime.update(c.current)
    c.current=state('ChampSelect')
    monkeypatch.setattr(c,'send_chat',lambda *args:actions.append('chat'),raising=False)
    b.queue_chat(c.current['session_id'],'test')
    b.valid_until=time()-1
    completion=[]
    b.control.submit(lambda:True,lambda *_:completion.append(1))
    hold.set()
    wait(lambda:completion)
    assert not actions


def test_incomplete_grant_is_rejected(desktop,monkeypatch):
    b,_,actions=desktop
    monkeypatch.setattr('dadan.bridge.check_license',lambda:dict(ok=True,status='试用中',trial=True))
    b.verify()
    wait(lambda:not b.in_activation)
    assert not b.access_valid() and not b.licenseInfo['ok']
    b.runtime.start()
    assert not b.live['running'] and not actions


def test_pending_auto_start_and_collapse_follow_new_delay(desktop, monkeypatch):
    b,c,_=desktop
    now=[50.]
    monkeypatch.setattr('dadan.runtime.monotonic',lambda:now[0])
    monkeypatch.setattr(b.queries,'update',lambda _phase:None)
    b.change('auto_start_on_connect',True)
    b.change('lol_launch_to_overlay',True)
    b.runtime.update(c.current)
    assert b.runtime.autostart==55 and b.runtime.overlay_at==55
    now[0]=52.
    b.change('auto_start_on_connect_delay',12)
    b.change('lol_launch_to_overlay_delay',8)
    b.runtime.update(c.current)
    assert b.runtime.autostart==62 and b.runtime.overlay_at==58
    now[0]=56.
    b.runtime.update(c.current)
    assert not b.live['running']
    b.change('auto_start_on_connect_delay',4)
    b.runtime.update(c.current)
    assert b.live['running']


def test_early_close_does_not_commit_invalid_code(desktop,monkeypatch):
    b,c,actions=desktop
    notices=[]
    b.activationFinished.connect(lambda *values:notices.append(values))
    b.send('activate','wrong')
    wait(lambda:bool(notices))
    assert notices==[(False,'无效')] and b.access_valid()
    assert b.licenseInfo['expiry']=='永久' and not actions
