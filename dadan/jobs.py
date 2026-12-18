"""Bounded single-owner I/O queues. Results cross to Qt only through queued signals."""
import logging
from collections import deque
from threading import Thread, Event, Condition

from PySide6.QtCore import QObject, Signal, Slot, Qt


class Lane(QObject):
    finished = Signal(object, object, object)

    def __init__(self, name, parent):
        super().__init__(parent)
        self.pending = deque()
        self.lock = Condition()
        self.done = Event()
        self.finished.connect(self.deliver, Qt.QueuedConnection)
        self.thread = Thread(name=name, target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.pending or self.done.is_set())
                if not self.pending:
                    return
                op, callback, key = self.pending.popleft()
            result = err = None
            try:
                result = op()
            except Exception as exc:
                err = type(exc).__name__
                logging.warning('%s: %s', self.thread.name, err)
            if not self.done.is_set():
                self.finished.emit(callback, result, err)

    @Slot(object, object, object)
    def deliver(self, callback, result, error):
        if not self.done.is_set():
            callback(result, error)

    def submit(self, work, callback, key=None):
        with self.lock:
            if self.done.is_set():
                return
            # Each save is a complete snapshot. Replace only adjacent pending saves.
            if key and self.pending and self.pending[-1][2] == key:
                self.pending.pop()
            if len(self.pending) < (25 if key == 'settings' else 24):
                self.pending.append((work, callback, key))
                self.lock.notify()
                return
        callback(None, '等待中的请求过多')

    def close(self, drain=False):
        with self.lock:
            self.done.set()
            if not drain:
                self.pending.clear()
            self.lock.notify()


class ClientLane(Lane):
    """A client instance is never shared across worker threads."""
    def __init__(self, name, parent):
        self.client = None
        self.paths = None
        super().__init__(name,parent)

    def get(self, paths):
        if self.client is None or paths != self.paths:
            from .client import Client
            if self.client is not None:
                self.client.close()
            self.client = Client(game_dir=paths[0] or None, launcher=paths[1] or None)
            self.paths = paths
        return self.client

    def run(self):
        try:
            super().run()
        finally:
            if self.client is not None:
                self.client.close()
