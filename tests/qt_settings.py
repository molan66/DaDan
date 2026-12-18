"""Exercise the real QML, settings persistence, trial, expiry and activation offline."""
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import os
import sys
import time
import winreg

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PySide6.QtCore import QObject, Qt, QEvent, QPoint, QPointF, qInstallMessageHandler
from PySide6.QtTest import QTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import create_app, create_view
from dadan.bridge import Bridge
from dadan.storage import licensing as lic, license_state, license_crypto


def wait(condition, seconds=3):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic()<end:
        QTest.qWait(15)
    assert condition()


def run(temp):
    assert os.environ.get('DADAN_OFFLINE') == '1'
    assert Path(os.environ['APPDATA']).resolve().is_relative_to(temp.resolve())
    assert Path(os.environ['LOCALAPPDATA']).resolve().is_relative_to(temp.resolve())
    assert license_state.REGISTRY_KEY.startswith('Software\\Dadan8.Test.')
    now=[time.time()]
    lic.clock = SimpleNamespace(now=lambda: now[0])
    components=['ui-test-board','ui-test-cpu','ui-test-serial','ui-test-disk']
    lic.collect_components = lambda: components
    key=Ed25519PrivateKey.generate()
    lic.PUBLIC_KEY_HEX=key.public_key().public_bytes_raw().hex()
    payload=b'\x01'+b''.join(lic.slot_digests(components))+bytes(4)+b'\x01'
    code=license_crypto.encode_license(payload,key.sign(payload))
    warnings=[]
    qInstallMessageHandler(lambda _, __, message: warnings.append(message) if '.qml:' in message else None)
    app=create_app()
    b=Bridge(temp/'local'/'Dadan8')
    # Do not let a local game client be queried even if the machine is logged in.
    b.runtime.timer.timeout.disconnect()
    b.runtime.timer.timeout.connect(b.runtime.authorized)
    engine=create_view(b)
    w=engine.rootObjects()[0]
    w.requestActivate()
    b.begin()
    shots=temp/'review'
    shots.mkdir(exist_ok=True)

    def shot(name):
        QTest.qWait(100)
        assert w.grabWindow().save(str(shots/(name+'.png')))

    def seek(parent,name):
        if parent.objectName()==name:
            return parent
        for child in parent.childItems():
            match=seek(child,name)
            if match is not None:
                return match
        return None

    def item(name):
        result=seek(w.contentItem(),name)
        assert result is not None,name
        return result

    def click(name,dx=0,dy=0):
        obj=item(name)
        point=obj.mapToScene(QPointF(obj.width()/2,obj.height()/2)).toPoint()+QPoint(dx,dy)
        QTest.mouseClick(w,Qt.LeftButton,Qt.NoModifier,point)
        QTest.qWait(36)

    def edit(setting,digits):
        click('number_'+setting)
        QTest.keyClick(w,Qt.Key_A,Qt.ControlModifier)
        if not digits:
            QTest.keyClick(w,Qt.Key_Backspace)
        for digit in digits:
            QTest.keyClick(w,getattr(Qt,'Key_'+digit))

    def saved(setting,value):
        wait(lambda: b.saved[setting]==value and b.settings[setting]==value)
        assert b.store.load()[setting]==value
        box=item('number_'+setting)
        assert box.property('value')==value
        assert box.property('contentItem').property('text')==str(value)

    def accept():
        agreement=w.findChild(QObject,'firstAgreement')
        assert agreement is not None and agreement.property('opened')
        assert not item('acceptAgreement').isEnabled() and agreement.property('seconds')>0
        assert not b.license_timer.isActive() and not b.runtime.timer.isActive()
        assert license_state.read() is None
        shot('first')
        if '--full-countdown' in sys.argv:
            wait(lambda:item('acceptAgreement').isEnabled(), 38)
        else:
            agreement.setProperty('seconds',0)
        click('acceptAgreement')
        wait(lambda:b.licenseInfo['trial'] and b.access_valid())
        assert b.licenseInfo['days']==7 and b.store.load()['agreement_accepted']
        assert b.valid_until==now[0]+7*86400
        assert item('mainStart').isEnabled()

    try:
        QTest.qWait(180)
        accept()
        b.send('section',4)
        shot('trial')
        assert item('machineId').property('text')==lic.machine_id(components)
        b.send('section',0)
        QTest.qWait(130)
        setting='auto_play_again_delay'
        for action, digits,expected in [
                (Qt.Key_Return,'12',12),('space','13',13),('plus','7',8),
                ('minus','20',19),('max','30',30),(Qt.Key_Enter,'0',0),
                (Qt.Key_Tab,'003',3),(Qt.Key_Escape,'8',3),(Qt.Key_Return,'',3),
                (Qt.Key_Return,'999',30),('toggle','22',22),('other','11',11)]:
            edit(setting,digits)
            if isinstance(action, str):
                dx,dy={'space':(-145,0),'plus':(44,0),'minus':(-44,0),'max':(44,0),
                       'other':(0,-68),'toggle':(125,0)}[action]
                click('number_'+setting,dx,dy)
            else:
                QTest.keyClick(w,action)
            saved(setting,expected)
            assert not item('number_'+setting).hasActiveFocus(),action
        assert not b.settings['auto_play_again']
        for field, digits, expected in [('auto_queue_delay','20',20),('auto_accept_delay','19',15),
                                        ('auto_start_on_connect_delay','120',120)]:
            edit(field,digits)
            QTest.keyClick(w,Qt.Key_Return)
            saved(field,expected)
        assert item('saveStatus').isVisible()
        shot('saved')
        b.send('section',6)
        QTest.qWait(90)
        edit('lol_launch_to_overlay_delay','28')
        click('nav0')
        wait(lambda:b.saved['lol_launch_to_overlay_delay']==28 and b.page==0)
        b.send('section',2)
        QTest.qWait(110)
        click('number_team_power_fetch_count',44)
        saved('team_power_fetch_count',25)
        b.send('section',3)
        QTest.qWait(110)
        for theme in ('light','dark'):
            b.change('theme',theme)
            for size in ('compact','original','standard'):
                click('textSize_'+size)
                wait(lambda:b.saved['text_size']==size)
                assert b.store.load()['text_size']==size
                b.send('section',0)
                shot('settings-'+theme+'-'+size)
                assert item('number_auto_queue_delay').property('font').pixelSize()=={
                    'compact':13,'standard':14,'original':15}[size]
                b.send('section',3)
                QTest.qWait(80)
        shot('appearance')
        b.send('page',0)
        b.send('start',0)
        assert b.live['running']
        now[0]+=7*86400
        b.runtime.authorized()
        assert not b.live['running']
        wait(lambda:not b.in_activation and '试用已结束' in b.licenseInfo['status'])
        assert not item('mainStart').isEnabled() and item('openActivation').isVisible()
        shot('expired')
        click('openActivation')
        assert b.page==3
        shot('locked')
        w.resize(860,590)
        b.change('theme','light')
        QTest.qWait(120)
        shot('locked-compact')
        edit_code=item('activationCode')
        edit_code.setProperty('text','not-a-code')
        click('activateDevice')
        wait(lambda:bool(item('activationError').property('text')))
        assert not b.access_valid()
        shot('bad-code')
        edit_code.setProperty('text',code)
        edit_code.forceActiveFocus()
        QTest.keyClick(w,Qt.Key_Return)
        wait(lambda:b.access_valid() and not b.in_activation)
        assert not edit_code.property('text') and not item('activationError').property('text')
        assert b.licenseInfo['expiry']=='永久'
        assert lic.check().activated
        shot('activated')
        b.send('page',0)
        assert item('mainStart').isEnabled()
        assert not any(code in row['text'] for row in b.logs)
        assert not warnings, warnings[:10]
        print('UI checks passed')
    finally:
        b.close()
        engine.deleteLater()
        app.sendPostedEvents(None,QEvent.DeferredDelete)
        qInstallMessageHandler(None)


if __name__ == '__main__':
    license_state.REGISTRY_KEY = 'Software\\Dadan8.Test.'+uuid4().hex
    try:
        run(Path(sys.argv[1]))
    finally:
        with suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER,license_state.REGISTRY_KEY)
