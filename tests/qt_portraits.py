"""Exercise the first-use panel, image cache and visible Qt Quick pixels offline."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, Qt, qInstallMessageHandler
from PySide6.QtTest import QTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import create_app, create_view
from dadan.bridge import Bridge
from dadan.client import Client
from dadan.storage.store import Store
from test_portraits import Images, png, wait


def exercise(output):
    assert os.environ['DADAN_OFFLINE'] == '1'
    assert Path(os.environ['APPDATA']).resolve().is_relative_to(output.resolve())
    assert Path(os.environ['LOCALAPPDATA']).resolve().is_relative_to(output.resolve())
    output.mkdir(exist_ok=True, parents=True)
    warnings = []
    qInstallMessageHandler(lambda _, __, msg: warnings.append(msg) if '.qml:' in msg else None)
    app = create_app()
    client = Images()
    root = output / 'local' / 'test # 头像'
    Store(root).save(dict(agreement_accepted=True, preferred_champions=[1]))
    b = Bridge(root)
    engine = create_view(b)
    w = engine.rootObjects()[0]
    # No Bridge.begin(), license access, real timer, desktop singleton or real client.
    def descendants(parent):
        yield parent
        for child in parent.childItems():
            yield from descendants(child)

    def item(name):
        return next(x for x in descendants(w.contentItem()) if x.objectName() == name)

    def shot(name):
        QTest.qWait(85)
        screen = w.grabWindow()
        assert not screen.isNull() and screen.save(str(output / (name + '.png')))
        return screen

    def check_pixels(name, expected):
        screen = shot(name)
        portraits = [x for x in descendants(item('heroLibrary'))
                     if x.objectName() == 'portrait' and x.isVisible() and x.property('cid') == 1]
        assert len(portraits) == 2, len(portraits)  # grid and saved priority
        for p in portraits:
            assert p.property('loaded') and p.property('imageSource') == b.heroIcons['1']
            center = p.mapToScene(QPointF(p.width()/2, p.height()/2))
            # Offscreen images may report DPR 1 even when QT_SCALE_FACTOR is set.
            color = screen.pixelColor(round(center.x()*screen.width()/w.width()),
                                      round(center.y()*screen.height()/w.height()))
            assert color.name() == expected, (color.name(), expected, name)

    try:
        with patch('dadan.client.Client', lambda **kwargs: Client(transport=client)):
            wait(lambda: not b.hero_sync.reading)
            b.send('page', 1)
            shot('first')
            assert not item('heroSearch').isVisible() and not item('heroLibrary').isVisible()
            assert item('heroConnectionTitle').property('text') == '请先连接客户端'
            assert '自动获取并缓存英雄头像' in item('heroConnectionHint').property('text')
            assert not client.catalogs and not client.icons
            w.resize(860, 590)
            b.change('theme', 'light')
            b.change('text_size', 'original')
            shot('first-small')
            assert not item('heroConnectionHint').property('truncated')
            client.fail_catalog = True
            client.poll(b)
            wait(lambda: b.heroStatus['state'] == 'error')
            shot('retry')
            button = item('heroRefresh')
            assert button.isVisible() and button.isEnabled()
            client.fail_catalog = False
            client.release.clear()
            sample = png(0xffee4466, size=128)
            client.images = {hero['id']:sample for hero in b.heroes}
            target = button.mapToScene(QPointF(button.width()/2, button.height()/2))
            QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, target.toPoint())
            wait(client.started.is_set)
            assert item('heroConnectionTitle').property('text') == '正在获取英雄头像…'
            shot('loading')
            client.release.set()
            wait(lambda: b.heroStatus['state'] == 'ready', 10)
            assert len(b.heroIcons) == len(client.icons) == 173
            check_pixels('cached', '#ee4466')
            client.disconnect(b)
            check_pixels('offline', '#ee4466')
            client.images[1] = png(0xff3355ee, size=128)
            client.images[2] = b'broken'
            client.poll(b)
            wait(lambda: b.heroStatus['state'] == 'error', 10)
            assert len(client.icons) == 346 and b.hero_sync.failed == [2]
            check_pixels('refreshed', '#3355ee')
            assert not item('heroConnectionPanel').isVisible()
            b.send('clean', ['heroes'])
            wait(lambda: b.heroStatus['state'] == 'cleared')
            assert item('heroConnectionPanel').isVisible() and item('heroRefresh').isVisible()
            assert b.settings['preferred_champions'] == [1] and not b.heroIcons
            assert not warnings, warnings[:8]
            print('Portrait QML and pixel checks passed')
    finally:
        client.release.set()
        b.close()
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
        app.processEvents()


if __name__ == '__main__':
    exercise(Path(sys.argv[1]).resolve())
