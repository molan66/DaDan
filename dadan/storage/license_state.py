"""Redundant, per-user Windows protection for offline usage history.

This records time and whether an entitlement has been used. It never grants
a paid license. Only a freshly verified Ed25519 signature can do that.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import winreg

REGISTRY_KEY = r'Software\Dadan8'
REGISTRY_VALUE = 'DeviceHistory'
STATE_NAME = 'device-history.dat'
_MAX_BYTES = 16 * 1024
_DOMAIN = b'Dadan8/DeviceHistory/v1\0'
_UI_FORBIDDEN = 1


class InvalidHistory(Exception):
    """Evidence exists but no protected history could be recovered."""


class _Blob(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('data', ctypes.c_void_p)]


def _dpapi(data: bytes, *, encrypt: bool) -> bytes:
    """Bind to the current Windows user. Never show a password prompt."""
    api = ctypes.WinDLL('crypt32.dll', use_last_error=True)
    release = ctypes.WinDLL('kernel32.dll', use_last_error=True).LocalFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_void_p
    convert = api.CryptProtectData if encrypt else api.CryptUnprotectData
    blob = ctypes.POINTER(_Blob)
    convert.argtypes = [blob, ctypes.c_void_p, blob, ctypes.c_void_p, ctypes.c_void_p,
                        wintypes.DWORD, blob]
    convert.restype = wintypes.BOOL
    buf = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buf))
    out = _Blob()
    if not convert(ctypes.byref(source), None, None, None, None, _UI_FORBIDDEN, ctypes.byref(out)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out.data, out.length)
    finally:
        release(out.data)


def valid_timestamp(value):
    return (type(value) in (int, float) and 0 < value < 253402214400
            and math.isfinite(value))


@dataclass(frozen=True)
class History:
    started: float | None
    seen: float
    activated: bool = False

    def __post_init__(self):
        if (type(self.activated) is not bool or not valid_timestamp(self.seen)
                or (self.started is None and not self.activated)
                or (self.started is not None and
                    (not valid_timestamp(self.started) or self.started > self.seen))):
            raise ValueError('invalid device history')

    def seal(self):
        payload = _DOMAIN + json.dumps(asdict(self), allow_nan=False).encode('ascii')
        return _dpapi(hashlib.sha256(payload).digest() + payload, encrypt=True)

    @classmethod
    def open(cls, data):
        if not isinstance(data, bytes) or not 0 < len(data) <= _MAX_BYTES:
            raise ValueError('invalid device history size')
        raw = _dpapi(data, encrypt=False)
        payload = raw[32:]
        if not payload.startswith(_DOMAIN) or hashlib.sha256(payload).digest() != raw[:32]:
            raise ValueError('invalid device history checksum')
        fields = json.loads(payload[len(_DOMAIN):])
        if not isinstance(fields, dict) or set(fields) != {'started', 'seen', 'activated'}:
            raise ValueError('invalid device history schema')
        return cls(**fields)


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix='device-', suffix='.tmp', delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _files():
    roaming = Path(os.environ.get('APPDATA') or Path.home()) / 'LOLScript'
    local = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'Dadan8'
    return (roaming / STATE_NAME, local / STATE_NAME)


def _read_registry():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY) as key:
        value, kind = winreg.QueryValueEx(key, REGISTRY_VALUE)
        if kind != winreg.REG_BINARY:
            raise ValueError('invalid device history type')
        return value


def _write_registry(data):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REGISTRY_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, REGISTRY_VALUE, 0, winreg.REG_BINARY, data)


def _read_file(path):
    with path.open('rb') as f:
        return f.read(_MAX_BYTES + 1)


def read() -> History | None:
    """Use the earliest start, the latest observed clock and any paid-use flag."""
    records = []
    damaged = False
    for path in (*_files(), None):
        try:
            data = _read_registry() if path is None else _read_file(path)
            records.append(History.open(data))
        except FileNotFoundError:
            continue
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            damaged = True
    if not records:
        if damaged:
            raise InvalidHistory
        return None
    return History(min((r.started for r in records if r.started is not None), default=None),
                   max(r.seen for r in records), any(r.activated for r in records))


def save(record: History) -> bool:
    """Heal missing or stale replicas without depending on a single writable location."""
    data = record.seal()
    saved = False
    for path in (None, *_files()):
        try:
            if path is None:
                _write_registry(data)
            else:
                atomic_write(path, data)
            saved = True
        except OSError:
            continue
    return saved
