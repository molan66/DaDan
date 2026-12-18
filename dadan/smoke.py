"""Isolated, deterministic UI exercise. Only used by --self-test."""
from pathlib import Path
import os
import traceback
from PySide6.QtCore import QObject, QTimer, Qt, QPoint, QPointF
from PySide6.QtTest import QTest


class Smoke:
    def __init__(self, app, desktop):
        self.app, self.d = app, desktop
        self.w, self.b = desktop.main, desktop.b
        assert self.b.demo
        self.dest = Path(os.environ['DADAN_SHOTS']) if os.environ.get('DADAN_SHOTS') else None
        if self.dest: self.dest.mkdir(parents=True, exist_ok=True)
        self.steps = self.scenarios()
        self.count = 0

    def shot(self, name, w=None):
        w=w or self.w
        image=w.grabWindow()
        assert not image.isNull(), name
        if self.dest: assert image.save(str(self.dest/(name+'.png')))
        self.count+=1

    def click(self,x,y):
        QTest.mouseClick(self.w, Qt.LeftButton, Qt.NoModifier, QPoint(x,y))

    def item(self,name):
        result=self.find_item(self.w.contentItem(),name)
        assert result is not None,name
        return result

    def find_item(self,root,name):
        if root.objectName()==name:
            return root
        for child in root.childItems():
            result=self.find_item(child,name)
            if result is not None:
                return result
        return None

    def click_item(self,name):
        item=self.item(name)
        point=item.mapToScene(QPointF(item.width()/2,item.height()/2))
        self.click(round(point.x()),round(point.y()))

    def loaded(self,item):
        count=int(item.objectName()=='portrait' and bool(item.property('loaded')))
        return count+sum(self.loaded(child) for child in item.childItems())

    def synthetic_icons(self):
        # Test only, in the temporary preview directory. No game artwork is embedded.
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QImage
        image=QImage(32,32,QImage.Format_RGB32)
        for hero in self.b.heroes:
            image.fill(0xff305070 + (hero['id'] % 6)*0x071508)
            out=QBuffer()
            out.open(QIODevice.WriteOnly)
            assert image.save(out,'PNG')
            assert self.b.hero_sync.cache.save(hero['id'],bytes(out.data()))
        self.b.hero_sync.restore()

    def scenarios(self):
        import ssl
        from .client import Client
        from .game.local import _CA
        from .storage import licensing
        from .storage.store import _HOME_SHORTCUT_OPTIONS
        assert ssl.create_default_context(cafile=_CA).cert_store_stats()['x509_ca']>0
        assert not Client().snapshot()['connected'] and self.b.demo
        assert len(self.b.heroes)==173 and licensing.TRIAL_DAYS==7
        try:
            licensing.verify_code('无效输入')
        except licensing.LicenseError:
            pass
        else:
            raise AssertionError('无效授权码未被拒绝')
        self.shot('home')
        original_shortcuts=list(self.b.settings['home_shortcuts'])
        original_auto_queue=self.b.settings['auto_queue']
        original_return=self.b.settings['auto_play_again']
        self.click_item('editHomeShortcuts')
        yield
        editor=self.w.findChild(QObject,'homeShortcutEditor')
        assert editor is not None and editor.property('opened')
        self.shot('home-shortcut-editor')
        self.click_item('shortcutOption_auto_queue')
        yield
        assert 'auto_queue' not in self.b.settings['home_shortcuts']
        self.click_item('shortcutOption_auto_play_again')
        yield
        assert self.b.settings['home_shortcuts'][-1]=='auto_play_again'
        assert self.b.settings['auto_queue']==original_auto_queue
        assert self.b.settings['auto_play_again']==original_return
        editor.close()
        yield
        assert self.item('home_auto_play_again').isVisible()
        self.shot('home-custom-shortcuts')
        self.b.change('home_shortcuts',[])
        yield
        assert self.item('emptyHomeShortcuts').isVisible()
        self.shot('home-empty-shortcuts')
        self.b.change('home_shortcuts',original_shortcuts)
        yield
        self.click_item('editHomeShortcuts')
        yield
        options=self.item('homeShortcutOptions').property('contentItem')
        options.setProperty('contentY',max(0,options.property('contentHeight')-options.height()))
        yield
        self.click_item('shortcutOption_team_power_post_chat')
        yield
        assert 'team_power_post_chat' in self.b.settings['home_shortcuts']
        self.shot('home-shortcut-editor-bottom')
        editor.close()
        self.b.change('home_shortcuts',original_shortcuts)
        yield
        account=self.item('accountProfileAction')
        for point in (QPointF(24,24),QPointF(account.width()*.7,16)):
            target=account.mapToScene(point)
            self.click(round(target.x()),round(target.y()))
            yield
            details=self.w.findChild(QObject,'accountDetails')
            assert details is not None and details.property('opened')
            self.shot('account-details' if point.x()==24 else 'account-name-details')
            details.close()
            yield
        action = self.w.findChild(QObject, 'clientAction')
        assert action is not None and action.property('text') == '查看小窗'
        saved = self.b.snapshot
        for error, label, frame in [('客户端已运行，连接文件为空', '连接设置', 'client-unavailable'),
                                    ('等待本机英雄联盟客户端启动并登录', '启动 LOL', 'client-closed')]:
            self.b.snapshot = {'connected': False, 'error': error}
            self.b.runtime.present()
            yield
            assert action.property('text') == label
            self.shot(frame)
        self.b.snapshot = saved
        self.b.runtime.present()
        yield
        if self.d.tray:
            self.w.close()
            yield
            assert not self.w.isVisible() and self.d.tray.isVisible()
            self.d.menu.actions()[0].trigger()
            yield
            assert self.w.isVisible()
        self.b.snapshot={'connected':False,'phase':'None'}
        self.b.runtime.present()
        self.click(352,36)
        yield
        assert self.b.page==1
        assert not self.b.heroIcons and not self.item('heroLibrary').isVisible()
        assert self.item('heroConnectionTitle').property('text')=='请先连接客户端'
        assert self.item('heroConnectionPanel').isVisible() and not self.item('heroSearch').isVisible()
        self.shot('heroes-first')
        self.b.snapshot=saved
        self.b.runtime.present()
        self.synthetic_icons()
        for _ in range(16):
            if self.loaded(self.w.contentItem())>=25:
                break
            yield
        if self.loaded(self.w.contentItem())<25:
            raise AssertionError((self.loaded(self.w.contentItem()),self.w.isVisible(),self.w.isExposed()))
        assert self.item('heroLibrary').isVisible() and len(self.b.heroIcons)==173
        self.shot('heroes')
        self.click(460,36)
        yield
        assert self.b.page==2
        self.shot('history')
        for _ in range(16):
            if self.loaded(self.w.contentItem())>=6:
                break
            yield
        assert self.loaded(self.w.contentItem())>=6
        self.click(120,222)
        yield
        assert len(self.b.detail.get('players',[]))==10
        self.shot('detail')
        self.b.send('detail','')
        for i in range(7):
            self.b.send('section',i)
            yield
            self.shot('settings'+str(i))
            if i == 0:
                field = 'auto_play_again_delay'
                original = self.b.settings[field]
                for digit, finish in [(7,'return'), (8,'space')]:
                    self.click_item('number_'+field)
                    yield
                    QTest.keyClick(self.w,Qt.Key_A,Qt.ControlModifier)
                    QTest.keyClick(self.w,Qt.Key_7 if digit == 7 else Qt.Key_8)
                    if finish == 'return':
                        QTest.keyClick(self.w,Qt.Key_Return)
                    else:
                        box = self.item('number_'+field)
                        pos = box.mapToScene(QPointF(-130,box.height()/2))
                        self.click(round(pos.x()),round(pos.y()))
                    yield
                    assert self.b.settings[field] == digit
                    assert not self.item('number_'+field).hasActiveFocus()
                self.b.change(field,original)
            if i == 3:
                for size in ('compact','original','standard'):
                    self.click_item('textSize_'+size)
                    yield
                    assert self.b.settings['text_size'] == size
        self.b.send('page',4)
        yield
        self.shot('logs')
        self.d.handle('mini')
        self.d.team.show()
        yield
        self.shot('mini',self.d.mini)
        self.shot('team',self.d.team)
        self.d.team.hide()
        self.b.send('bench',81)
        assert self.b.live['current']==81 and self.b.live['preinput']==81
        self.b.snapshot.update(phase='ReadyCheck',session_id='ready',current=0,bench=[],ready_seconds=9,
                              ready_state='InProgress',ready_response='None')
        self.b.runtime.update(self.b.snapshot.copy())
        yield
        # A native window covered by another test window may defer polishing.
        # Read back once before measuring the phase-dependent window geometry.
        self.d.mini.grabWindow()
        yield
        for _ in range(12):
            if self.d.mini.height()<380:
                break
            yield
        assert self.d.mini.height()<380,self.d.mini.height()
        yield
        accept_button=self.find_item(self.d.mini.contentItem(),'readyAcceptButton')
        decline_button=self.find_item(self.d.mini.contentItem(),'readyDeclineButton')
        assert accept_button is not None and decline_button is not None
        assert accept_button.isEnabled() and decline_button.isEnabled()
        self.shot('ready',self.d.mini)
        self.b.send('accept',0)
        assert self.b.live['ready_response']=='Accepted'
        yield
        assert not accept_button.isEnabled() and decline_button.isEnabled()
        self.b.send('decline',0)
        assert self.b.live['ready_response']=='Declined'
        yield
        assert accept_button.isEnabled() and not decline_button.isEnabled()
        self.b.send('accept',0)
        assert self.b.live['ready_response']=='Accepted'
        yield
        assert not accept_button.isEnabled() and decline_button.isEnabled()
        assert self.b.settings['auto_queue'] is False
        self.b.change('auto_queue',original_auto_queue)
        self.b.snapshot.update(phase='InProgress')
        self.b.runtime.present()
        assert not self.d.mini.isVisible()
        self.b.send('stop',0)
        self.b.send('set',{'key':'theme','value':'light'})
        self.b.snapshot={'connected':False,'phase':'None'}
        self.b.queries.clear()
        self.b.runtime.present()
        self.w.resize(860,590)
        self.b.send('page',0)
        self.b.change('home_shortcuts',sorted(_HOME_SHORTCUT_OPTIONS))
        yield
        shortcuts=self.item('homeShortcuts').property('contentItem')
        assert shortcuts.property('contentHeight')>shortcuts.height()
        self.shot('compact-all-shortcuts')
        shortcuts.setProperty('contentY',shortcuts.property('contentHeight')-shortcuts.height())
        yield
        self.shot('compact-all-shortcuts-bottom')
        self.b.change('home_shortcuts',original_shortcuts)
        for i in range(5):
            self.b.send('page',i)
            yield
            if i==1:
                assert self.item('heroLibrary').isVisible() and not self.b.live['connected']
                self.shot('heroes-offline-cache')
                self.b.send('clean',['heroes'])
                for _ in range(16):
                    yield
                    if not self.b.hero_sync.reading:
                        break
                assert not self.b.heroIcons and self.item('heroConnectionPanel').isVisible()
                assert self.item('heroConnectionTitle').property('text')=='请先连接客户端'
            self.shot(f'compact{i}')
        self.b.send('page',0)
        self.d.handle('showMain')
        self.b.runtime.start()
        yield
        assert not self.w.isVisible() and self.d.mini.isVisible()
        self.shot('main-hidden-mini-visible',self.d.mini)
        self.d.handle('showMain')
        yield
        assert self.w.isVisible()
        self.b.runtime.stop()
        yield
        assert self.w.isVisible() and not self.d.mini.isVisible()
        self.b.publish(settings={**self.b.settings,'lol_launch_to_overlay':True,
                                 'lol_launch_to_overlay_delay':0})
        self.b.runtime.update(dict(connected=True,phase='Lobby',session_id='overlay',
                                   account_id='demo-overlay'))
        yield
        assert not self.w.isVisible() and self.d.mini.isVisible()
        self.shot('connection-collapse-mini-visible',self.d.mini)
        self.d.handle('showMain')
        self.b.runtime.update(dict(connected=False,phase='None'))
        self.b.publish(settings={**self.b.settings,'lol_launch_to_overlay':False})
        yield
        assert self.w.isVisible()
        self.b.publish(settings={**self.b.settings,'agreement_accepted':False})
        yield
        self.shot('agreement')

    def begin(self):
        QTimer.singleShot(520,self.step)

    def step(self):
        try:
            next(self.steps)
            QTimer.singleShot(180,self.step)
        except StopIteration:
            if self.dest: (self.dest/'result.txt').write_text(f'{self.count} frames OK, {self.w.rendererInterface().graphicsApi()}, tray={bool(self.d.tray)}')
            self.app.exit(0)
        except Exception:
            if self.dest: (self.dest/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
            traceback.print_exc()
            self.app.exit(3)
