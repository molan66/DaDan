"""Refresh the text catalogue and portraits independently of control and match reads."""
from time import monotonic

from .local import merge_heroes
from .storage.portraits import PortraitCache


class HeroSync:
    BATCH = 16

    def __init__(self, bridge):
        self.b = bridge
        self.cache = PortraitCache(bridge.store)
        self.serial = 0
        self.read_serial = 0
        self.reading = False
        self.connection = None
        self.pending = False
        self.retry_at = float('inf')
        self.failed = []

    def _connection(self):
        s = self.b.snapshot
        if self.b.demo or self.b.closing or not s.get('connected') or not s.get('account_id'):
            return None
        return s['account_id'], s.get('connection_id')

    def _state(self, state, done=0, total=0):
        self.b.publish(heroStatus=dict(state=state, done=done, total=total))

    def _catalog(self, rows):
        b = self.b
        if rows:
            merged = merge_heroes(rows, b.heroes)
            if merged != b.heroes:
                b._heroes = merged
                b.lookup = {row['id']: row for row in merged}
                b.heroesChanged.emit()

    def restore(self):
        """Read a validated local snapshot, including any heroes newer than the static list."""
        self.read_serial += 1
        read = self.read_serial
        self.reading = True
        self._state('reading')

        def show(result, error):
            if read != self.read_serial:
                return
            self.reading = False
            rows, icons = result or ([], {})
            self._catalog(rows)
            icons = {k: v for k, v in icons.items() if int(k) in self.b.lookup}
            self.b.publish(heroIcons=icons)
            self._state('cleared' if self.connection and not icons else 'idle')
            self.update()

        self.b.portraits.submit(self.cache.load, show)

    def disconnect(self):
        self.serial += 1
        self.connection = None
        self.pending = False
        self.failed = []
        self.retry_at = float('inf')
        if not self.reading and not self.b.closing:
            self._state('idle')

    def before_clean(self):
        # The clean operation runs on this same worker, behind any in-flight write.
        # Stay empty until the next connection or a user-initiated refresh.
        self.disconnect()
        self.read_serial += 1
        self.reading = True
        self.connection = self._connection()
        self.b.publish(heroIcons={})
        self._state('reading')

    def update(self, *, manual=False):
        key = self._connection()
        if not key or self.reading:
            return
        if key != self.connection:
            self.disconnect()
            self.connection = key
        elif self.pending or (not manual and monotonic() < self.retry_at):
            return
        self.serial += 1
        serial = self.serial
        self.pending = True
        self.retry_at = float('inf')
        b, paths = self.b, self.b.paths
        self._state('fetching')

        def current():
            return serial == self.serial and not b.portraits.done.is_set()

        def checked(client):
            snapshot = client.snapshot()
            if not snapshot.get('connected') or snapshot.get('account_id') != key[0]:
                raise RuntimeError('英雄数据连接已变更')
            return snapshot.get('connection_id')

        def fetch():
            if not current():
                return None
            client = b.portraits.get(paths)
            generation = checked(client)
            rows = client.champion_catalog()
            if not rows or checked(client) != generation:
                raise RuntimeError('客户端英雄目录不可用')
            if current():
                self.cache.save_catalog(rows)
            return generation, rows

        def received(result, error):
            if not current():
                return
            if error or not result:
                self.pending = False
                self.retry_at = monotonic() + 60
                self._state('error')
                b.log('客户端英雄目录暂时无法更新，稍后自动重试', 'warn')
                return
            generation, rows = result
            self._catalog(rows)
            wanted = set(self.failed)
            ids = [row['id'] for row in rows if not wanted or row['id'] in wanted]
            preferred = {cid: i for i, cid in enumerate(b.settings['preferred_champions'])}
            cached = set(b.heroIcons)
            ids.sort(key=lambda cid: (str(cid) in cached, preferred.get(cid, len(preferred)), cid))
            self.failed = []
            self._state('fetching', 0, len(ids))
            batch(generation, ids, 0)

        def batch(generation, ids, start):
            group = ids[start:start + self.BATCH]
            if not group:
                self.pending = False
                if self.failed:
                    self.retry_at = monotonic() + 60
                    self._state('error', len(ids) - len(self.failed), len(ids))
                    b.log(f'有 {len(self.failed)} 张英雄头像未能更新，稍后自动重试', 'warn')
                else:
                    self._state('ready', len(ids), len(ids))
                    b.log(f'已从客户端更新英雄头像，共 {len(ids)} 张')
                return

            def download():
                if not current():
                    return None
                client = b.portraits.get(paths)
                images = {}
                for cid in group:
                    if not current():
                        return None
                    images[cid] = client.champion_icon(cid)
                if not current() or checked(client) != generation:
                    raise RuntimeError('英雄头像连接已变更')
                updated = {}
                for cid, data in images.items():
                    if not current():
                        return None
                    url = self.cache.save(cid, data)
                    if url:
                        updated[str(cid)] = url
                return updated

            def show(updated, error):
                if not current():
                    return
                if error or updated is None:
                    self.failed.extend(ids[start:])
                    batch(generation, ids, len(ids))
                    return
                if updated:
                    b.publish(heroIcons={**b.heroIcons, **updated})
                self.failed.extend(cid for cid in group if str(cid) not in updated)
                end = start + len(group)
                self._state('fetching', end, len(ids))
                batch(generation, ids, end)

            b.portraits.submit(download, show)

        b.portraits.submit(fetch, received)
