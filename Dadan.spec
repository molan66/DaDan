# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, SPECPATH)
from tools.build_identity import HERO_FILES, version_info

name = '大蛋小助手'
a = Analysis(['main.py'], pathex=[], binaries=[],
             datas=[('ui', 'ui'), *((name, 'assets/heroes') for name in HERO_FILES),
                    ('dadan/game/riotgames.pem','dadan/game')],
             hiddenimports=['PySide6.QtSvg'],
             excludes=['issuer','numpy','PIL','pytest','tkinter','PySide6.QtWebEngineCore'],
             noarchive=False)

def required(entry):
    path=entry[0].replace('\\','/')
    if path.endswith(('.qmltypes','.qmlc','.pdb','/qpdf.dll')):
        return False
    if '/qml/' in path:
        folder=str(PurePosixPath(path.split('/qml/',1)[1]).parent)
        return folder in {'QtQml','QtQml/Models','QtQml/WorkerScript', 'QtQuick','QtQuick/Window',
                          'QtQuick/Layouts','QtQuick/Templates','QtQuick/Controls',
                          'QtQuick/Controls/impl','QtQuick/Controls/Basic','QtQuick/Controls/Basic/impl'}
    if '/plugins/' in path:
        return path.split('/plugins/',1)[1].split('/')[0] in {'platforms','imageformats','styles','iconengines','tls','networkinformation'}
    if path.startswith('PySide6/Qt6') and path.endswith('.dll'):
        return PurePosixPath(path).stem[3:] in {'Core','Gui','Widgets','Network','Test','Svg','SvgWidgets',
               'Qml','QmlMeta','QmlModels','QmlWorkerScript','QmlIntegration','Quick','QuickTemplates2',
               'QuickLayouts','QuickControls2','QuickControls2Impl','QuickControls2Basic','QuickControls2BasicStyleImpl',
               'QuickWidgets','OpenGL','OpenGLWidgets','DBus','PrintSupport','Xml','Concurrent'}
    return not path.startswith(('PySide6/translations/','PySide6/resources/','PySide6/QtWebEngine'))

pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,list(filter(required,a.binaries)),list(filter(required,a.datas)),[],
        name=name,debug=False,strip=False,upx=False,
        console=False,icon='ui/art/app.ico',version=version_info(Path(SPECPATH), name))
