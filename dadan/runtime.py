"""Own the lifecycle on the GUI thread. Only the control lane can issue game actions."""
from time import monotonic
from PySide6.QtCore import QTimer

from . import presentation as fmt
from .flow import Flow


class Runtime:
    def __init__(self, b):
        self.b = b
        self.flow = Flow()
        self.started = self.stopped = 0
        self.inflight = False
        self.epoch = 0
        self.next_poll = 0
        self.stopping = False
        self.autostart = None
        self.auto_since = 0
        self.fired = False
        self.last_snapshot = 0
        self.last_account = ''
        self.request_started = 0
        self.launch_pending = False
        self.overlay_at = None
        self.overlay_since = 0
        self.overlay_account = ''
        self.overlay_handled_account = ''
        self.response_version = 0
        self.timer = QTimer(b,interval=250)
        self.timer.timeout.connect(self.pulse)

    def present(self):
        b = self.b
        snap=b.snapshot
        now=monotonic()
        view=self.flow.view(now)
        connected=snap.get('connected',False)
        phase=snap.get('phase') or 'None'
        title=fmt.PHASES.get(phase,'等待客户端') if connected else '等待连接'
        if self.stopping:
            title='正在全部停止'
        if self.autostart is not None and not self.fired:
            view['countdown']=f'将在 {max(0, int(self.autostart-now+.99))} 秒后启动'
        if not connected:
            view['notice']=snap.get('error') or '等待客户端连接'
        connection_issue=not connected and bool(snap.get('error')) and snap.get('error')!='等待本机英雄联盟客户端启动并登录'
        if connected and not view['notice']:
            view['notice']=title
        live=dict(view,connected=connected,phase=phase,phaseName=title,connectionIssue=connection_issue,
                  mode={3270:'海克斯大乱斗',2400:'海克斯大乱斗',450:'极地大乱斗',420:'单双排',440:'灵活组排'}.get(snap.get('queue_id'),''),
                  current=snap.get('current',0),bench=snap.get('bench',[]),locked=snap.get('locked',False),
                  side=snap.get('my_side','') if phase=='ChampSelect' else '',
                  ready_response=snap.get('ready_response',''),ready_state=snap.get('ready_state',''),
                  ready_seconds=snap.get('ready_seconds',0),
                  stopping=self.stopping,wins=b.score[0],losses=b.score[1],
                  elapsed=fmt.elapsed((self.stopped or now)-self.started if self.started else 0))
        b.publish(live=live)

    def authorized(self):
        b=self.b
        if b.demo:
            return True
        if b.access_valid():
            return True
        if b.valid_until is not None:
            b.valid_until=None
            self.autostart=None
            b.publish(licenseInfo=dict(b.licenseInfo,ok=False,trial=False,days=0,expiry='',
                                       status='正在重新检查授权'))
            if b.live.get('running'):
                self.stop()
            if not b.in_activation:
                b.verify()
        return False

    def cancel_overlay(self):
        """Respect an explicit request to keep the main window open."""
        self.overlay_at = None
        account = self.b.snapshot.get('account_id') or ''
        if account:
            self.overlay_account = account
            self.overlay_handled_account = account

    def update_overlay(self, snapshot, now):
        b = self.b
        account = snapshot.get('account_id') or ''
        if not snapshot.get('connected'):
            self.overlay_at = None
            self.overlay_account = ''
            return
        if (not b.settings['lol_launch_to_overlay'] or not account
                or (not b.demo and not b.access_valid())):
            self.overlay_at = None
            self.overlay_account = ''
            return
        if account != self.overlay_account:
            self.overlay_account = account
            self.overlay_at = None
            if account != self.overlay_handled_account:
                self.overlay_since = now
                self.overlay_at = now + b.settings['lol_launch_to_overlay_delay']
        if self.overlay_at is not None:
            self.overlay_at = self.overlay_since + b.settings['lol_launch_to_overlay_delay']
        if self.overlay_at is not None and now >= self.overlay_at:
            self.overlay_at = None
            self.overlay_handled_account = account
            b.windowRequested.emit('collapse')

    def start(self, automatic=False):
        b=self.b
        if b.elevation_pending:
            b.toast.emit('正在请求管理员权限，请稍候')
            return
        if self.stopping or b.live.get('running') or not b.settings['agreement_accepted']:
            return
        if not self.authorized():
            if not automatic:
                b.show_license()
                b.toast.emit(b.licenseInfo.get('status') or '授权检查中，请稍候')
            return
        self.fired=True
        self.started=monotonic()
        self.stopped=0
        b.score=[0,0]
        b.queries.waiting_result=False
        self.epoch+=1
        self.flow.start()
        self.present()
        b.log('脚本已启动' if b.live['connected'] else '脚本已启动，等待客户端连接')
        account = b.snapshot.get('account_id') or ''
        if account:
            self.overlay_account = account
            self.overlay_handled_account = account
        self.overlay_at = None
        b.windowRequested.emit('collapse')

    def stop(self, all_off=False):
        b=self.b
        if self.stopping:
            return
        self.epoch+=1
        self.fired=True
        self.autostart=None
        self.stopping=all_off
        self.present()
        b.publish(team=[])
        if all_off:
            b.log('正在请求退出英雄联盟')
            self.launch('quit')
        else:
            self.finish_stop()

    def finish_stop(self,discard=False):
        if not self.stopped:
            self.stopped=monotonic()
        actions=self.flow.stop()
        if not self.stopping and not discard:
            self.execute(actions)
        self.stopping=False
        self.present()
        self.b.log('脚本已停止，设置已保留')
        self.b.windowRequested.emit('stopped')

    def launch(self,kind):
        b=self.b
        if kind=='launch':
            if self.launch_pending or self.stopping:
                return
            self.launch_pending=True
        paths=b.paths
        token=self.epoch
        account=b.snapshot.get('account_id','') if kind=='quit' else ''
        def done(result,err):
            if kind=='launch':
                self.launch_pending=False
            status,text=result or (
                'failed',
                '无法启动登录器，请检查安装目录和文件权限' if err else '客户端操作失败')
            b.log(text,'info' if status=='ok' else 'warn')
            if status!='ok':
                b.toast.emit(text)
            if kind=='quit':
                QTimer.singleShot(3000,b,self.finish_stop)
        if b.demo:
            done(('skip','演示模式不操作真实客户端'),None)
        else:
            allowed=lambda:self.epoch==token and not b.control.done.is_set()
            b.control.submit(lambda:b.control.get(paths).perform(dict(kind=kind,allowed=allowed,account_id=account)),done)

    def manual(self,name,value):
        b=self.b
        if not self.authorized():
            b.show_license()
            return
        if self.stopping or not b.live['running']:
            b.toast.emit('请先启动脚本')
            return
        actions=self.flow.manual(name,value,b.snapshot,b.settings,monotonic())
        if name=='decline' and actions:
            # A manual refusal is an explicit request to stop searching again.
            b.change('auto_queue',False)
        self.execute(actions)
        self.present()

    def execute(self,actions):
        b=self.b
        for action in actions:
            token=self.epoch
            paths=b.paths
            kind=action['kind']
            cfg=b.settings
            account=b.snapshot.get('account_id','')
            hero_names={cid:row.get('name','') for cid,row in b.lookup.items()}
            if kind in ('accept','decline'):
                self.response_version+=1
            def run(a=action,token=token,paths=paths,cfg=cfg,response=self.response_version,
                    account=account,hero_names=hero_names):
                def reason():
                    if self.epoch!=token or b.control.done.is_set(): return '操作已取消'
                    if a['kind'] in ('accept','decline') and self.response_version!=response: return '已按最新选择更新'
                    if a.get('preinput') and b._live.get('preinput')!=a['target']: return '预输入已更改'
                    if a['kind']!='cancel_queue' and not b.access_valid(): return '授权已失效'
                    if not a.get('manual') and cfg!=b._settings and a['kind']!='cancel_queue': return '设置已更改，操作取消'
                    return ''
                if message:=reason():
                    return 'cancelled',message
                result=b.control.get(paths).perform(dict(a,allowed=lambda:not reason(),
                                                        account_id=account,hero_names=hero_names))
                if result[0]=='skip' and (message:=reason()):
                    return 'cancelled',message
                return result

            def received(result,err,a=action,token=token):
                if self.epoch!=token:
                    if a['kind']=='queue' and result and not b._live.get('running'):
                        b.log(result[1],'warn' if result[0]=='unknown' else 'info')
                    return
                status,message=result or ('unknown','未能确认操作结果')
                self.flow.result(a,status,monotonic())
                b.log(message,'info' if status in ('ok','cancelled') else 'warn')
                self.next_poll=0
                self.present()
            if b.demo:
                s=b.snapshot
                if kind=='swap' and action['target'] in s['bench']:
                    s['bench']=[s['current'] if i==action['target'] else i for i in s['bench']]
                    s['current']=action['target']
                if kind in ('accept','decline'):
                    s['ready_response']='Accepted' if kind=='accept' else 'Declined'
                received(('ok','离线演示操作完成'),None)
            else:
                b.control.submit(run,received)

    def pulse(self):
        b=self.b
        now=monotonic()
        self.present()
        if b.demo or not b.settings['agreement_accepted'] or self.stopping:
            return
        self.authorized()
        if b.elevation_pending:
            return
        if self.inflight and b.snapshot.get('connected') and now-self.request_started>10:
            self.update(dict(connected=False,phase='None',error='客户端响应超时，正在等待恢复'))
        if self.inflight or now<self.next_poll:
            return
        self.inflight=True
        self.request_started=now
        paths=b.paths
        def received(snapshot,err):
            self.inflight=False
            if paths==b.paths and not self.stopping and monotonic()-self.request_started<=10:
                self.update(snapshot or {'connected':False,'phase':'None','error':'客户端连接异常，正在重试'})
        b.control.submit(lambda:b.control.get(paths).snapshot(),received)

    def update(self,s):
        b=self.b
        now=monotonic()
        old=b.snapshot
        connected=s.get('connected')
        uid=s.get('account_id') or ''
        changed=bool(connected and uid and self.last_account and self.last_account!=uid)
        if (old.get('connected') and not connected) or changed:
            self.epoch+=1
            # A transient LCU failure must not re-arm auto-start after Stop.
            # An account change also requires an explicit manual restart.
            self.fired=self.fired or changed
            b.queries.clear()
            if changed:
                if b.live['running']:
                    self.finish_stop(discard=True)
                b.score=[0,0]
                b.log('账号已切换，已清空上个账号的会话数据')
        if connected and uid:
            self.last_account=uid
        b.snapshot=s
        b.account_id=(uid or b.account_id) if connected else ''
        if not connected or not b.settings['auto_start_on_connect'] or self.fired or not self.authorized():
            self.autostart=None
        elif not b.live['running']:
            if self.autostart is None:
                self.auto_since=now
            self.autostart=self.auto_since+b.settings['auto_start_on_connect_delay']
            if now>=self.autostart:
                self.start(True)
        if connected != old.get('connected'):
            b.log('已连接英雄联盟客户端' if connected else '连接中断，等待恢复')
        if not connected and s.get('error') and s.get('error')!=old.get('error'):
            b.log(s['error'],'warn')
        if connected and s.get('phase')!=old.get('phase'):
            b.log(fmt.PHASES.get(s['phase'],'客户端阶段变化'))
        if self.authorized():
            if (s.get('phase')=='ReadyCheck' and s.get('ready_response')=='Declined'
                    and b.settings.get('auto_queue')):
                # Also honor a refusal made directly in the game client.
                b.change('auto_queue',False)
            self.execute(self.flow.tick(s,b.settings,now))
        self.present()
        self.update_overlay(s,now)
        b.queries.update(old.get('phase'))
        self.last_snapshot=now
        self.next_poll=now+(.42 if s.get('phase') in ('ReadyCheck','ChampSelect') else .88 if connected else 2.45)
