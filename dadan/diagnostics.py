"""Bounded on-disk diagnostics. Do not record exception payloads or user data."""
import logging
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path


def install(logs):
    handler=RotatingFileHandler(logs/'desktop.log',maxBytes=1048576,backupCount=3,encoding='utf-8',delay=True)
    logging.basicConfig(handlers=[handler],format='%(asctime)s %(levelname)s %(message)s',level=logging.INFO)
    def report(kind,value,tb):
        frames=' > '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(tb)[-10:])
        logging.error('%s %s',kind.__name__,frames)
        if sys.stderr is not None:
            sys.__excepthook__(kind,value,tb)
    sys.excepthook=report
    threading.excepthook=lambda a:report(a.exc_type,a.exc_value,a.exc_traceback)


def clean_cache(store,keys):
    active=store.root/'logs'/'desktop.log'
    for handler in logging.getLogger().handlers:
        if ('logs' in keys and isinstance(handler,RotatingFileHandler)
                and Path(handler.baseFilename)==active):
            handler.acquire()
            try:
                if handler.stream:
                    handler.stream.close()
                    handler.stream=None  # FileHandler reopens on next record
                return store.clean(keys)
            finally:
                handler.release()
    return store.clean(keys)
