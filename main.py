"""大蛋小助手 · Windows desktop entry point."""
import argparse
import faulthandler
import logging
import os
from pathlib import Path
import sys
import tempfile
import time

import PySide6

# QML plugins also load Qt DLLs from this directory. Keep the Windows
# directory handle alive for the whole process, including frozen builds.
_QT_DLL_DIRECTORY = (os.add_dll_directory(str(Path(PySide6.__file__).resolve().parent))
                     if os.name == 'nt' else None)

from PySide6.QtCore import QUrl, QLockFile, QCoreApplication, QEvent
from PySide6.QtGui import QIcon, QFontDatabase, QFont
from PySide6.QtNetwork import QLocalServer,QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QApplication, QMessageBox

from dadan.bridge import Bridge
from dadan.local import Store
from dadan.privilege import is_admin, restart_elevated
from dadan.windows import Desktop

BASE=Path(__file__).resolve().parent


def create_app():
    app=QApplication([sys.argv[0]])
    app.setApplicationName('大蛋小助手')
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(BASE/'ui/art/app.ico')))
    if app.platformName()=='offscreen':
        for f in ['msyh.ttc','msyhbd.ttc','segoeui.ttf','seguisb.ttf','seguiemj.ttf','consola.ttf']:
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+f)
    font=QFont('Microsoft YaHei UI')
    font.setPixelSize(14)
    app.setFont(font)
    return app


def create_view(bridge):
    engine=QQmlApplicationEngine()
    engine.rootContext().setContextProperty('bridge',bridge)
    engine.load(QUrl.fromLocalFile(str(BASE/'ui/Main.qml')))
    if not engine.rootObjects():
        raise RuntimeError('主窗口加载失败')
    return engine


def single_instance(app,root,key='DadanDesktop8',*,wait_for_handoff=False):
    root.mkdir(parents=True,exist_ok=True)
    # On Windows more than one QLocalServer can listen on the same pipe.
    deadline=time.monotonic()+30 if wait_for_handoff else 0
    while True:
        lock=QLockFile(str(root/'desktop.lock'))
        lock.setStaleLockTime(0)
        if lock.tryLock(0):
            server=QLocalServer(app)
            server.setSocketOptions(QLocalServer.UserAccessOption)
            if not server.listen(key):
                lock.unlock()
                if wait_for_handoff and time.monotonic()<deadline:
                    time.sleep(.1)
                    continue
                raise RuntimeError('单实例服务无法启动')
            server.instance_lock=lock
            return server
        if not wait_for_handoff:
            client=QLocalSocket()
            client.connectToServer(key)
            if client.waitForConnected(700):
                client.disconnectFromServer()
                return None
            raise RuntimeError('单实例服务无法启动')
        if time.monotonic()>=deadline:
            raise RuntimeError('管理员实例等待原实例退出超时')
        time.sleep(.1)


def _confirm_startup_elevation():
    return QMessageBox.question(
        None,'需要管理员权限',
        '已保存的“自动选英雄”需要管理员权限才能向游戏前台窗口发送输入。\n\n'
        '确认后将弹出 Windows UAC；允许后程序会以管理员权限重启。',
        QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes


def run():
    parser=argparse.ArgumentParser()
    parser.add_argument('--demo',action='store_true',help='使用临时目录和离线演示数据')
    parser.add_argument('--self-test',action='store_true',help='隔离运行桌面冒烟测试')
    parser.add_argument('--check-client',action='store_true',help='只读检查本机客户端的 LCU 阶段')
    parser.add_argument('--software',action='store_true',help='使用兼容的软件渲染，关闭 GPU 折射')
    parser.add_argument('--restart-elevated',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.check_client:
        from dadan.game.preflight import inspect_client
        return inspect_client()
    if args.software:
        os.environ['QT_QUICK_BACKEND']='software'
    preview=args.demo or args.self_test
    temp=tempfile.TemporaryDirectory(prefix='dadan-preview-') if preview else None
    root=Path(temp.name) if preview else Path(os.environ.get('LOCALAPPDATA',Path.home()))/'Dadan8'
    if preview: os.environ['DADAN_OFFLINE']='1'
    if args.self_test:
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        os.environ.setdefault('QSG_RHI_BACKEND','d3d11')
    app=create_app()
    server=single_instance(app,root,wait_for_handoff=args.restart_elevated) if not preview else None
    if not preview and server is None: return 0
    if not preview:
        store=Store(root)
        settings=store.load()
        if settings['agreement_accepted'] and settings['auto_select_champion'] and is_admin() is False:
            if _confirm_startup_elevation() and restart_elevated():
                server.close()
                server.instance_lock.unlock()
                return 0
            settings['auto_select_champion']=False
            store.save(settings)
            QMessageBox.information(None,'自动选英雄已关闭',
                                    '未获得管理员权限，已关闭自动选英雄。')
    logs=root/'logs'
    logs.mkdir(exist_ok=True,parents=True)
    from dadan.diagnostics import install
    install(logs)
    crash=(root/'fault.log').open('a',encoding='utf-8')
    faulthandler.enable(crash)
    bridge=Bridge(root,preview)
    engine=create_view(bridge)
    main=engine.rootObjects()[0]
    desk=Desktop(main,bridge,app)
    if server:
        def wake():
            while server.hasPendingConnections():
                server.nextPendingConnection().deleteLater()
            desk.handle('showMain')
        server.newConnection.connect(wake)
    bridge.begin()
    if args.self_test:
        from dadan.smoke import Smoke
        smoke=Smoke(app,desk)
        smoke.begin()
    status=app.exec()
    desk.close(); bridge.close()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
    faulthandler.disable(); crash.close(); logging.shutdown()
    if server:
        server.close()
        server.instance_lock.unlock()
    if temp: temp.cleanup()
    return status


if __name__=='__main__':
    sys.exit(run())
