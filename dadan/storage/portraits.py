"""Client portrait cache. Decode on the image worker before publishing a local URL."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImageReader

from ..client import Client
from ..game.local import Unavailable
from .store import _redirected


_MAX_BYTES = 1_048_576


def _png(data):
    if not isinstance(data, bytes) or not data or len(data) > _MAX_BYTES:
        return b''
    if data.startswith(b'\x89PNG\r\n\x1a\n') and data.endswith(b'IEND\xaeB\x60\x82'):
        fmt = b'png'
    elif data.startswith(b'\xff\xd8\xff'):
        fmt = b'jpeg'
    else:
        return b''
    source = QBuffer()
    source.setData(data)
    source.open(QIODevice.ReadOnly)
    reader = QImageReader(source, fmt)
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if not 1 <= size.width() <= 512 or not 1 <= size.height() <= 512:
        return b''
    image = reader.read()
    if image.isNull():
        return b''
    if fmt == b'png':
        return data
    result = QBuffer()
    result.open(QIODevice.WriteOnly)
    return bytes(result.data()) if image.save(result, 'PNG') else b''


def _read(path):
    try:
        if not _redirected(path) and path.is_file() and path.stat().st_size <= _MAX_BYTES:
            with path.open('rb') as stream:
                return stream.read(_MAX_BYTES + 1)
    except OSError:
        pass
    return b''


def _write(path, data):
    """Replace only after a complete write. Identical refreshes incur no rewrite."""
    if _redirected(path):
        return False
    if _read(path) == data:
        return True
    stream = NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return True


def _url(path, data):
    # A changed file must invalidate Qt Quick's image cache even for an open delegate.
    return path.as_uri() + '?v=' + sha256(data).hexdigest()[:16]


class PortraitCache:
    def __init__(self, store):
        self.store = store
        self.folder = store.root / 'cache' / 'heroes'

    def _writable(self):
        if any(_redirected(p) for p in (self.store.root, self.folder.parent, self.folder)):
            return False
        self.folder.mkdir(parents=True, exist_ok=True)
        return self.folder.resolve().is_relative_to(self.store.root.resolve())

    def load(self):
        catalog, icons = [], {}
        try:
            for path, size in self.store._files('heroes'):
                if not 0 < size <= _MAX_BYTES:
                    continue
                data = _read(path)
                if path.name == 'catalog.json':
                    try:
                        catalog = Client.sanitize_catalog(json.loads(data))
                    except (ValueError, RecursionError, Unavailable):
                        continue
                elif _png(data):
                    icons[path.stem] = _url(path, data)
        except OSError:
            pass
        return catalog, icons

    def save_catalog(self, rows):
        try:
            data = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            return len(data) <= _MAX_BYTES and self._writable() and _write(self.folder / 'catalog.json', data)
        except (OSError, ValueError):
            return False

    def save(self, cid, data):
        if type(cid) is not int or not 0 < cid <= 1000:
            return ''
        png = _png(data)
        if not png:
            return ''
        path = self.folder / f'{cid}.png'
        try:
            if self._writable() and _write(path, png):
                return _url(path, png)
        except OSError:
            pass
        return ''
