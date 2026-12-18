"""No real client, account, licensing, installed files or artwork are used."""
import json
from pathlib import Path
from threading import Event, current_thread
from time import monotonic, sleep

import pytest
from PySide6.QtCore import QCoreApplication, QBuffer, QIODevice, QUrl
from PySide6.QtGui import QImage

from dadan.bridge import Bridge
from dadan.client import Client
from dadan.game.local import Unavailable
from dadan.storage.portraits import PortraitCache
from dadan.storage.store import Store


def png(color=0xffee4466, *, size=32, fmt='PNG'):
    image = QImage(size, size, QImage.Format_RGB32)
    image.fill(color)
    out = QBuffer()
    out.open(QIODevice.WriteOnly)
    assert image.save(out, fmt)
    return bytes(out.data())


def wait(condition, seconds=4):
    until = monotonic() + seconds
    while not condition() and monotonic() < until:
        QCoreApplication.processEvents()
        # Yield Python as well as Qt so the image worker can finish its real file I/O.
        sleep(.004)
    assert condition()


def row(cid):
    return dict(id=cid, name=f'测试{cid}', alias=f'Hero{cid}', roles=['mage'])


@pytest.fixture
def cache(tmp_path):
    return PortraitCache(Store(tmp_path / '独立目录 #1'))


def test_validate_reuse_and_repair_local_cache(cache, monkeypatch):
    assert cache.load() == ([], {}) and not cache.folder.exists()
    original = png()
    first = cache.save(1, original)
    path = cache.folder / '1.png'
    assert Path(QUrl(first).toLocalFile()) == path and path.read_bytes() == original
    assert cache.save_catalog([row(1)])
    assert cache.load() == ([row(1)], {'1':first})
    with monkeypatch.context() as guard:
        def no_write(*args, **kwargs):
            pytest.fail('a matching refresh must not rewrite the cache')
        guard.setattr('dadan.storage.portraits.NamedTemporaryFile', no_write)
        assert cache.save(1, original) == first
        assert cache.save_catalog([row(1)])
    for data in (None, b'', b'<html>', b'\x89PNG', original[:-12], png(size=513), b'x'*1_048_577):
        assert not cache.save(1, data)
    for cid in (True, 0, -1, 1001, '../test', 1.0):
        assert not cache.save(cid, original)
    assert path.read_bytes() == original
    path.write_bytes(original[:20])
    (cache.folder/'catalog.json').write_text('{', encoding='utf8')
    assert cache.load() == ([], {})
    refreshed = cache.save(1, png(0xff123456, fmt='JPEG'))
    assert refreshed and refreshed != first and path.read_bytes().startswith(b'\x89PNG')
    assert cache.load() == ([], {'1':refreshed})
    (cache.folder/'catalog.json').write_text(json.dumps([dict(row(1), icon='file:///x', extra=42)]))
    assert cache.load()[0] == [row(1)]


def test_atomic_failure_and_whitelisted_cleanup(cache, monkeypatch):
    data = png()
    first = cache.save(2, data)
    assert cache.save_catalog([row(2)])
    unrelated = ['0.png', '1001.png', 'notes.txt', 'unrelated.json', '1.png.tmp', 'hero.png']
    for name in unrelated:
        (cache.folder/name).write_bytes(data)
    with monkeypatch.context() as guard:
        def fail(*args):
            raise PermissionError('simulated')
        guard.setattr(Path, 'replace', fail)
        assert not cache.save(2, png(0xff234567))
    assert cache.load() == ([row(2)], {'2':first})
    assert cache.store.scan()['heroes']['count'] == 2
    assert cache.store.clean(['avatars', 'icons'])['count'] == 0
    assert cache.store.clean(['heroes'])['count'] == 2
    assert {p.name for p in cache.folder.iterdir()} == set(unrelated)


def test_redirected_cache_is_ignored(cache, monkeypatch):
    assert cache.save(3, png())
    monkeypatch.setattr(Path, 'is_junction', lambda p: p == cache.folder.parent)
    assert not cache.save(1, png()) and not cache.save_catalog([row(1)])
    assert cache.load() == ([], {})
    assert cache.store.clean(['heroes'])['count'] == 0
    assert [p.name for p in cache.folder.iterdir()] == ['3.png']


class Images:
    """A GET-only transport shared by the real Client and the test driver."""
    def __init__(self):
        self.generation = 1
        self.account = 'synthetic'
        self.images = {1:png(), 2:png(), 999:png()}
        self.catalogs = 0
        self.icons = []
        self.started = Event()
        self.release = Event()
        self.release.set()
        self.fail_catalog = False

    def close(self): pass

    def connect(self):
        assert current_thread().name == 'portraits'

    def request(self, method, path, *, image=False):
        assert method == 'GET' and current_thread().name == 'portraits'
        if path.endswith('/current-summoner'):
            return dict(puuid=self.account)
        if path.endswith('/gameflow-phase'):
            return 'Lobby'
        if path.endswith('/champion-summary.json'):
            self.catalogs += 1
            if self.fail_catalog:
                raise Unavailable('稍后重试')
            return [row(cid) for cid in self.images]
        assert image and path.startswith('/lol-game-data/assets/v1/champion-icons/')
        cid = int(Path(path).stem)
        self.icons.append(cid)
        self.started.set()
        assert self.release.wait(3)
        return self.images[cid]

    def poll(self, b):
        b.queries.next_refresh = float('inf')
        b.runtime.update(dict(connected=True, phase='Lobby', account_id=self.account,
                              connection_id=self.generation))

    @staticmethod
    def disconnect(b):
        b.runtime.update(dict(connected=False, phase='None'))


@pytest.fixture
def system(tmp_path, monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.setenv('APPDATA', str(tmp_path / 'roaming'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    monkeypatch.setenv('DADAN_OFFLINE', '1')
    images = Images()
    monkeypatch.setattr('dadan.client.Client', lambda **kwargs: Client(transport=images))
    opened = []

    def start():
        b = Bridge(tmp_path / 'app')
        opened.append(b)
        wait(lambda: not b.hero_sync.reading)
        return b

    yield start, images
    images.release.set()
    for b in opened:
        b.close()
        assert not b.portraits.thread.is_alive()
    app.processEvents()


def test_first_connect_offline_restart_and_every_reconnect(system):
    start, images = system
    b = start()
    assert not b.heroIcons and not b.hero(1)['icon'] and images.catalogs == 0
    assert not (b.root / 'cache' / 'heroes').exists()
    b.change('preferred_champions', [2])
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    assert images.icons == [2, 1, 999] and images.catalogs == 1
    old = b.heroIcons.copy()
    assert len(old) == 3 and b.hero(999)['icon'] == old['999']
    for _ in range(12):
        images.poll(b)
    assert not b.hero_sync.pending and images.catalogs == 1
    images.disconnect(b)
    assert b.heroIcons == old
    b.close()
    b = start()
    assert b.heroIcons == old and b.hero(999)['name'] == '测试999'
    assert images.catalogs == 1
    images.images[1] = png(0xff779922)
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    assert b.heroIcons['1'] != old['1'] and b.heroIcons['2'] == old['2']
    images.disconnect(b)
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    images.generation += 1
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    images.account = 'other'
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    assert images.catalogs == 5 and images.icons == [2, 1, 999]*5


def test_failures_keep_images_and_retry_only_missing(system):
    start, images = system
    b = start()
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    original = b.heroIcons.copy()
    images.disconnect(b)
    images.fail_catalog = True
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'error')
    images.poll(b)
    assert b.heroIcons == original and images.catalogs == 2
    images.fail_catalog = False
    images.images[1] = b'invalid'
    images.images[2] = png(0xff332255)
    b.send('refreshHeroes', 0)
    wait(lambda: b.heroStatus['state'] == 'error')
    assert original['1'] == b.heroIcons['1'] and original['2'] != b.heroIcons['2']
    assert b.hero_sync.failed == [1]
    images.icons.clear()
    images.images[1] = png(0xff77aa22)
    b.hero_sync.retry_at = 0
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    assert images.icons == [1] and b.heroIcons['1'] != original['1']


def test_disconnect_cancels_inflight_images_before_storage(system):
    start, images = system
    b = start()
    images.release.clear()
    images.poll(b)
    wait(images.started.is_set)
    images.disconnect(b)
    images.release.set()
    flushed = Event()
    b.portraits.submit(lambda: True, lambda *_: flushed.set())
    wait(flushed.is_set)
    assert not b.heroIcons and not list(b.hero_sync.cache.folder.glob('*.png'))
    images.poll(b)
    wait(lambda: b.heroStatus['state'] == 'ready')
    assert images.icons == [1, 1, 2, 999]


def test_clean_during_download_stays_empty_until_requested(system):
    start, images = system
    b = start()
    images.release.clear()
    images.poll(b)
    wait(images.started.is_set)
    b.send('clean', ['heroes'])
    images.release.set()
    wait(lambda: b.heroStatus['state'] == 'cleared')
    assert not b.heroIcons and not b.store.scan()['heroes']['count']
    images.poll(b)
    assert not b.hero_sync.pending
    b.send('refreshHeroes', 0)
    wait(lambda: b.heroStatus['state'] == 'ready')
    assert len(b.heroIcons) == 3
    images.disconnect(b)
    b.send('clean', ['heroes'])
    wait(lambda: not b.hero_sync.reading)
    assert not b.heroIcons and not b.store.scan()['heroes']['count']
    assert b.heroStatus['state'] == 'idle'
