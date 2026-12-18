"""Qt windows, tray, and DPI-aware placement."""
import ctypes
import sys
from PySide6.QtCore import QObject, QSettings, QTimer, QPoint
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtWidgets import QMenu,QSystemTrayIcon

from .power import locate


class Desktop(QObject):
    def __init__(self,main,bridge,app):
        super().__init__(app)
        self.main=main
        self.b=bridge
        self.app=app
        self.mini=main.findChild(QWindow,'mini')
        self.team=main.findChild(QWindow,'team')
        self.cfg=QSettings(str(bridge.root/'windows.ini'),QSettings.IniFormat)
        self.tray=None
        self.want_mini=False
        self.mini.heightChanged.connect(self.clamp)
        self.restore(main,'main')
        self.restore(self.mini,'mini')
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.setup_tray()
        bridge.windowRequested.connect(self.handle)
        bridge.liveChanged.connect(self.sync)
        bridge.settingsChanged.connect(self.sync)
        bridge.licenseInfoChanged.connect(self.sync)
        bridge.teamChanged.connect(self.track)
        self.follow=QTimer(self,interval=250)
        self.follow.timeout.connect(self.track)
        self.sync()
        if sys.platform=='win32' and app.platformName()=='windows':
            pref=ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(main.winId()),33,ctypes.byref(pref),4)

    def restore(self,w,key):
        r=self.app.primaryScreen().availableGeometry()
        point=self.cfg.value(key,QPoint(r.center().x()-w.width()//2,r.center().y()-w.height()//2) if key=='main' else QPoint(r.right()-w.width()-24,r.top()+80))
        if isinstance(point,QPoint): w.setPosition(point)
        self.place(w)

    def place(self,w):
        screen=self.app.screenAt(w.position()) or self.app.primaryScreen()
        g=screen.availableGeometry()
        w.setPosition(max(g.left(),min(w.x(),g.right()-w.width()+1)),max(g.top(),min(w.y(),g.bottom()-w.height()+1)))

    def clamp(self,*_):
        self.place(self.mini)

    def setup_tray(self):
        self.tray=QSystemTrayIcon(self.app.windowIcon(),self)
        self.menu=QMenu()
        for label,cmd in [('主窗口','showMain'),('打开小窗','mini'),('启动脚本','start'),('设备授权','license'),('停止脚本','stop'),('退出大蛋','exit')]:
            action=self.menu.addAction(label)
            if cmd=='start':
                self.start_action=action
            action.triggered.connect(lambda checked=False,c=cmd:self.b.send(c,0))
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda why:self.handle('showMain') if why==QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def handle(self,cmd):
        if cmd=='exit':
            self.app.quit()
        elif cmd=='tray':
            if self.tray: self.main.hide()
            else: self.main.showMinimized()
        elif cmd=='showMain':
            self.b.runtime.cancel_overlay()
            if self.main.visibility()==QWindow.Minimized: self.main.showNormal()
            self.main.show(); self.main.raise_(); self.main.requestActivate()
        elif cmd in ('mini','collapse'):
            if not self.b.settings['agreement_accepted']:
                self.handle('showMain'); return
            self.want_mini=True
            if cmd=='collapse':
                self.sync()
                if self.mini.isVisible() or self.tray:
                    self.main.hide()
                else:
                    self.main.showMinimized()
                return
        elif cmd=='stopped':
            self.want_mini=False
            if not self.main.isVisible() or self.main.visibility()==QWindow.Minimized:
                self.handle('showMain')
        self.sync()

    def sync(self):
        s=self.b.live
        visible=self.want_mini and s['phase'] not in ('InProgress','GameStart','Reconnect')
        if self.mini.isVisible()!=visible: self.mini.setVisible(visible)
        if self.tray:
            self.tray.setToolTip('大蛋小助手 · '+s['phaseName']+(' · 运行中' if s['running'] else ' · 已停止'))
            self.start_action.setEnabled((self.b.demo or self.b.access_valid()) and not s['running'] and not s['stopping'])
        if s['phase']=='ChampSelect' and s['running'] and self.b.settings['team_power_panel'] and not self.b.demo:
            if not self.follow.isActive(): self.follow.start()
        else:
            self.follow.stop(); self.team.hide()

    def track(self):
        n=len(self.b.team)
        if not n or self.b.demo or not self.follow.isActive():
            self.team.hide(); return
        pos=locate(n)
        if not pos:
            self.team.hide(); return
        for screen in QGuiApplication.screens():
            rect=screen.geometry()
            d=screen.devicePixelRatio()
            x=round(rect.x()+(pos['x']-rect.x())/d)
            y=round(rect.y()+(pos['y']+34-rect.y())/d-34)
            if rect.contains(x,y):
                self.team.setProperty('step',pos['step']/d)
                self.team.setGeometry(x,y,max(232,round(pos['width']/d)),round(pos['step']*(n-1)/d)+68)
                if not self.team.isVisible(): self.team.show()
                return
        self.team.hide()

    def close(self):
        self.follow.stop()
        if self.tray: self.tray.hide()
        if self.main.visibility()!=QWindow.Maximized: self.cfg.setValue('main',self.main.position())
        self.cfg.setValue('mini',self.mini.position())
        self.cfg.sync()
        self.mini.hide(); self.team.hide(); self.main.hide()
