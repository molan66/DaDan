"""Public desktop view model. Exposes display data and a small command surface."""
import logging
import math
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Property, QTimer, Signal, Slot, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QMessageBox

from . import VERSION, presentation as fmt
from .jobs import ClientLane, Lane
from .hero_sync import HeroSync
from .local import Store, heroes, check_license, activate
from .storage import licensing
from .storage.store import _settings
from .queries import Queries
from .runtime import Runtime
from .privilege import is_admin, restart_elevated


class Bridge(QObject):
    toast = Signal(str)
    confirmStop = Signal()
    sectionRequested = Signal(int)
    windowRequested = Signal(str)
    settingsChanged = Signal()
    settingsSaved = Signal()
    liveChanged = Signal()
    logsChanged = Signal()
    profileChanged = Signal()
    matchesChanged = Signal()
    detailChanged = Signal()
    teamChanged = Signal()
    heroesChanged = Signal()
    heroIconsChanged = Signal()
    heroStatusChanged = Signal()
    pageChanged = Signal()
    licenseInfoChanged = Signal()
    licenseBusyChanged = Signal()
    activationFinished = Signal(bool,str)
    cacheInfoChanged = Signal()
    busyChanged = Signal()
    recordChanged = Signal()
    historyHintChanged = Signal()
    demo=Property(bool,lambda self:self._demo,constant=True)
    appVersion=Property(str,lambda self:VERSION,constant=True)
    heroes=Property('QVariantList',lambda self:self._heroes,notify=heroesChanged)
    heroIcons=Property('QVariantMap',lambda self:self._heroIcons,notify=heroIconsChanged)
    heroStatus=Property('QVariantMap',lambda self:self._heroStatus,notify=heroStatusChanged)
    page=Property(int,lambda self:self._page,notify=pageChanged)
    live=Property('QVariantMap',lambda self:self._live,notify=liveChanged)
    profile=Property('QVariantMap',lambda self:self._profile,notify=profileChanged)
    settings=Property('QVariantMap',lambda self:self._settings,notify=settingsChanged)
    licenseInfo=Property('QVariantMap',lambda self:self._licenseInfo,notify=licenseInfoChanged)
    licenseBusy=Property(bool,lambda self:self.in_activation,notify=licenseBusyChanged)
    matches=Property('QVariantList',lambda self:self._matches,notify=matchesChanged)
    detail=Property('QVariantMap',lambda self:self._detail,notify=detailChanged)
    team=Property('QVariantList',lambda self:self._team,notify=teamChanged)
    logs=Property('QVariantList',lambda self:self._logs,notify=logsChanged)
    cacheInfo=Property('QVariantList',lambda self:self._cacheInfo,notify=cacheInfoChanged)
    record=Property(str,lambda self:self._record,notify=recordChanged)
    busy=Property(bool,lambda self:self._busy,notify=busyChanged)
    historyHint=Property(str,lambda self:self._historyHint,notify=historyHintChanged)

    def __init__(self,root:Path,demo=False):
        super().__init__()
        self.root=root
        self._demo=demo
        self.store=Store(root)
        self._settings=_settings({'agreement_accepted':True,'preferred_champions':[68,81,111,103,99,222,245]}) if demo else self.store.load()
        self._heroes=heroes()
        self.lookup={h['id']:h for h in self._heroes}
        self._heroIcons={}
        self._heroStatus=dict(state='idle',done=0,total=0)
        self._live={}
        self._profile={}
        self._team=[]
        self._detail={}
        self._matches=[]
        self._cacheInfo=[]
        self._page=0
        self._logs=[]
        self._record=''
        self._historyHint='等待同步'
        self._busy=False
        self._licenseInfo=dict(ok=False,status='授权检查中',trial=False,days=0,machine='',expiry='')
        self.snapshot=dict(connected=False,phase='None')
        self.score=[0,0]
        self.account_id=''
        self.control=ClientLane('control',self)
        self.data=ClientLane('profile',self)
        self.details=ClientLane('detail',self)
        self.ratings=ClientLane('ratings',self)
        self.portraits=ClientLane('portraits',self)
        self.disk=Lane('local',self)
        self.hero_sync=HeroSync(self)
        self.queries=Queries(self)
        self.runtime=Runtime(self)
        self.runtime.present()
        self.saved=self.settings
        self.in_activation=False
        # None denies all automation, 0 denotes verified perpetual use.
        self.valid_until=None
        self.closing=False
        self.elevation_pending=False
        self.license_timer=QTimer(self,interval=600_000)
        self.license_timer.timeout.connect(self.verify)
        self.log('大蛋小助手已就绪')
        if demo:
            self.load_demo()
        else:
            self.hero_sync.restore()

    def begin(self):
        if (not self.demo and self.settings['agreement_accepted']
                and self.settings['auto_select_champion'] and is_admin() is not True):
            self.change('auto_select_champion',False)
            self.change('auto_select_champion',True)
            if self.elevation_pending:
                return
        if not self.demo and self.settings['agreement_accepted'] and not self.license_timer.isActive():
            self.verify()
            self.license_timer.start()
        if self.settings['agreement_accepted']:
            self.runtime.timer.start()

    def load_demo(self):
        from .demo import data
        self.snapshot,raw,self.demo_matches,self._team=data()
        self._profile=fmt.account(raw,self.root)
        self._licenseInfo['status']='离线演示'
        self.set_matches([fmt.summary(m) for m in self.demo_matches])
        self.runtime.started=time.monotonic()-8040
        self.score=[12,8]
        self.runtime.flow.start()
        self.runtime.flow.tick(self.snapshot,self.settings,time.monotonic())
        self.runtime.present()
        self.log('演示数据仅用于预览，不连接真实客户端')
        self.log('已进入选人阶段')

    def publish(self,**values):
        for name,value in values.items():
            if getattr(self,'_'+name)!=value:
                setattr(self,'_'+name,value)
                getattr(self,name+'Changed').emit()

    def log(self,text,level='info'):
        message=fmt.clean_log(text)
        if not message or (self._logs and self._logs[-1]['text']==message):
            return
        self.publish(logs=self._logs[-399:]+[dict(time=time.strftime('%H:%M:%S'),level=level,text=message)])
        logging.info('%s %s',level,message)

    @Slot(int,result='QVariantMap')
    def hero(self,cid):
        row=self.lookup.get(cid,dict(id=cid,name=f'英雄 {cid}' if cid else '未知英雄',title=''))
        return dict(row,icon=self._heroIcons.get(str(cid),''))

    @property
    def paths(self):
        return self._settings['game_dir'],self._settings['launcher']

    def set_matches(self,rows):
        wins=sum(r['win'] for r in rows)
        self.publish(matches=rows,record=f'{wins} 胜 {len(rows)-wins} 负   {wins/len(rows):.0%}' if rows else '',
                     historyHint='' if rows else '客户端暂无可用战绩')

    def access_valid(self):
        """Pure Python check also used by the worker just before each write."""
        deadline=self.valid_until
        if deadline is None or not self._settings['agreement_accepted'] or self.closing:
            return False
        try:
            return deadline==0 or licensing.clock.now()<deadline
        except licensing.ClockError:
            return False

    def show_license(self):
        self.windowRequested.emit('showMain')
        self.send('section',4)

    def verify(self,code=None):
        if self.demo:
            self.toast.emit('演示模式不执行授权操作')
            return
        if not self.settings['agreement_accepted'] or self.closing:
            return
        if self.in_activation:
            if code is not None:
                self.toast.emit('正在处理授权，请稍候')
            return
        self.in_activation=True
        self.licenseBusyChanged.emit()
        def done(result,err):
            self.in_activation=False
            self.licenseBusyChanged.emit()
            if err or not result:
                result=dict(self.licenseInfo,ok=False,trial=False,days=0,expiry='',status='授权检查失败')
            deadline=result.pop('_until',None)
            perpetual=result.get('expiry')=='永久' and not result.get('trial')
            if result.get('ok') and not perpetual and (
                    type(deadline) not in (float,int) or not math.isfinite(deadline) or deadline<=0):
                result.update(ok=False,trial=False,status='授权期限异常，请重新检查。',expiry='',days=0)
            if code is None or result['ok']:
                self.valid_until=(0 if perpetual else deadline) if result['ok'] else None
                if result['ok'] and not self.access_valid():
                    self.valid_until=None
                    result.update(ok=False,trial=False,status='授权已到期或时间异常，请重新检查。',expiry='',days=0)
                self.publish(licenseInfo=result)
                if not result['ok']:
                    self.runtime.autostart=None
                    if self.live['running']:
                        self.runtime.stop()
            if code is not None:
                self.activationFinished.emit(result['ok'],result['status'])
                if result['ok']:
                    self.toast.emit('激活成功')
                elif not self.access_valid() and self.licenseInfo.get('ok'):
                    self.runtime.authorized()
                elif not self.access_valid() and self.licenseInfo.get('status')=='正在重新检查授权':
                    self.verify()
        self.disk.submit(check_license if code is None else lambda:activate(code),done)

    def change(self,key,value):
        if key not in self.settings:
            raise KeyError(key)
        if self.elevation_pending:
            self.toast.emit('正在请求管理员权限，请稍候')
            return
        previous=self.settings
        new=_settings({**previous,key:value})
        if previous==new:
            return
        admin=is_admin() if key=='auto_select_champion' and value and not self.demo else True
        if admin is None:
            self.toast.emit('无法确认管理员权限，自动选英雄尚未开启')
            self.log('管理员权限检查失败，未请求重启','warn')
            return
        if admin is False:
            if self.live.get('running'):
                self.toast.emit('请先停止脚本，再开启自动选英雄；权限重启会关闭并重启程序')
                return
            self.elevation_pending=True
            answer=QMessageBox.question(
                None,'需要管理员权限',
                '自动选英雄需要以管理员身份运行，才能向前台游戏窗口发送输入。\n\n'
                '确认后将保存设置并弹出 Windows UAC；允许后程序会以管理员权限重启。',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer!=QMessageBox.StandardButton.Yes:
                self.elevation_pending=False
                self.toast.emit('已取消开启自动选英雄')
                return
            self.publish(settings=new)

            def saved(_result,error):
                if error:
                    self.elevation_pending=False
                    if self._settings==new:
                        self.publish(settings=previous)
                    self.toast.emit('设置保存失败，未请求管理员权限')
                    self.log('无法保存自动选英雄设置，已取消提权','error')
                    self.begin()
                    return
                self.saved=new
                if restart_elevated():
                    self.log('已请求管理员权限，正在交接给新实例')
                    QCoreApplication.quit()
                    return
                if self._settings==new:
                    self.publish(settings=previous)
                self.saved=previous
                self.toast.emit('未获得管理员权限，自动选英雄已关闭')
                self.log('UAC 已取消或提权启动失败，已关闭自动选英雄','warn')

                def restored(_value,restore_error):
                    self.elevation_pending=False
                    if restore_error:
                        self.log('自动选英雄已在界面关闭，但设置回写失败','error')
                    else:
                        self.saved=previous
                    self.begin()
                self.disk.submit(lambda:self.store.save(previous),restored,key='settings')

            self.disk.submit(lambda:self.store.save(new),saved,key='settings')
            return
        consent=key=='agreement_accepted'
        if not consent or self.demo:
            self.publish(settings=new)
        if key in ('game_dir','launcher'):
            self.runtime.stop()
            self.queries.clear()
            self.runtime.update({'connected':False,'phase':'None'})
        if key=='team_power_panel' and not value:
            self.publish(team=[])
        if self.demo:
            self.settingsSaved.emit()
            return
        def done(result,err):
            if err:
                if self._settings==new:
                    self.publish(settings=self.saved)
                self.toast.emit('设置未能保存，已恢复上次成功保存的配置')
                self.log('无法保存设置，请检查磁盘空间和目录权限','error')
            else:
                self.saved=new
                if not consent:
                    self.settingsSaved.emit()
                if consent and value:
                    self.publish(settings=new)
                    self.begin()
        self.disk.submit(lambda:self.store.save(new),done,key='consent' if consent else 'settings')

    def cache(self,keys=None):
        cleaning_heroes=isinstance(keys,list) and 'heroes' in keys
        if cleaning_heroes:
            self.hero_sync.before_clean()
        def work():
            from .diagnostics import clean_cache
            result=clean_cache(self.store,keys) if keys else None
            scan=self.store.scan()
            return [dict(key=k,name=fmt.CATEGORIES[k],**v) for k,v in scan.items()],result
        def done(pair,err):
            if cleaning_heroes:
                self.hero_sync.restore()
            if err:
                self.toast.emit('缓存目录无法读取')
                return
            rows,result=pair
            self.publish(cacheInfo=rows)
            if result:
                self.toast.emit('清理完成，已删除 {count} 项，失败 {failed} 项'.format(**result))
        (self.portraits if cleaning_heroes else self.disk).submit(work,done)

    def queue_chat(self,sid,text):
        if self.demo or not self.access_valid() or not self._live.get('running'):
            return
        paths=self.paths
        token=self.runtime.epoch
        def allowed():
            return (token==self.runtime.epoch and not self.control.done.is_set() and self.access_valid()
                    and self._live.get('running') and self._settings['team_power_post_chat']
                    and self._settings['team_power_panel'])
        def send():
            if not allowed():
                return False
            client=self.control.get(paths)
            fresh=client.snapshot()
            if allowed() and fresh.get('phase')=='ChampSelect' and sid==fresh.get('session_id'):
                return client.send_chat(text,allowed)
            return False
        self.control.submit(send,lambda ok,err:self.log('已发送队友战力' if ok else '战力消息未确认，请检查选人聊天', 'info' if ok else 'warn'))

    @Slot(str,'QVariant')
    def send(self,name,value):
        try:
            if hasattr(value,'toVariant'):
                value=value.toVariant()
            if name=='page' and value in range(5):
                self.publish(page=int(value))
            elif name=='section':
                self.publish(page=3)
                self.sectionRequested.emit(int(value))
            elif name=='start': self.runtime.start()
            elif name in ('stop','stopAll','closeMini'):
                self.runtime.stop(name=='stopAll')
                if name=='closeMini': self.windowRequested.emit('showMain')
            elif name in ('accept','decline','bench','resume'): self.runtime.manual(name,value)
            elif name=='launch': self.runtime.launch('launch')
            elif name=='confirmStop': self.confirmStop.emit()
            elif name=='refresh': self.queries.refresh()
            elif name=='refreshHeroes': self.hero_sync.update(manual=True)
            elif name=='detail': self.queries.open_detail(str(value))
            elif name=='prefer': self.change('preferred_champions',value)
            elif name=='set': self.change(value['key'],value['value'])
            elif name=='activate': self.verify(str(value))
            elif name=='license': self.show_license()
            elif name=='recheck': self.verify()
            elif name=='clearLogs': self.publish(logs=[])
            elif name=='copy':
                QGuiApplication.clipboard().setText(str(value))
                self.toast.emit('已复制')
            elif name in ('scan','clean'): self.cache(value if name=='clean' else None)
            elif name=='chooseDir':
                path=QFileDialog.getExistingDirectory(None,'选择英雄联盟安装目录')
                if path: self.change('game_dir',path)
            elif name=='chooseLauncher':
                path=QFileDialog.getOpenFileName(None,'选择英雄联盟登录器','','英雄联盟登录器 (Client.exe LeagueClient.exe)')[0]
                if path: self.change('launcher',path)
            elif name in ('mini','showMain','tray','exit'): self.windowRequested.emit(name)
            else: self.log('暂不支持此操作','warn')
        except Exception as exc:
            self.log(f'操作异常 {name} · {type(exc).__name__}','error')
            self.toast.emit('操作没有完成，请查看日志')

    def close(self):
        if self.closing:
            return
        self.closing=True
        self.runtime.timer.stop()
        self.license_timer.stop()
        self.runtime.epoch+=1
        self.queries.clear()
        clients=(self.control,self.data,self.details,self.ratings,self.portraits)
        for lane in clients:
            lane.close()
        self.disk.close(drain=True)
        self.disk.thread.join(3)
        if self.disk.thread.is_alive():
            logging.error('退出时本地保存超时')
        deadline=time.monotonic()+.65
        for lane in clients:
            lane.thread.join(max(0,deadline-time.monotonic()))
