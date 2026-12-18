"""Keep real account state out of every test, including the Windows registry."""
from contextlib import suppress
from uuid import uuid4
import winreg

import pytest

from dadan.storage import license_state


@pytest.fixture(autouse=True)
def temporary_device_history(monkeypatch, tmp_path):
    monkeypatch.setenv('APPDATA', str(tmp_path / 'roaming'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    name = 'Software\\Dadan8.Test.' + uuid4().hex
    monkeypatch.setattr(license_state, 'REGISTRY_KEY', name)
    try:
        yield
    finally:
        with suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
