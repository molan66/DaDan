"""Run the Qt Quick UI in its own process so it cannot share a test QCoreApplication."""
from pathlib import Path
import os
import subprocess
import sys


def test_settings_and_activation_ui(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software',
               DADAN_OFFLINE='1', PYTHONUTF8='1', APPDATA=str(tmp_path/'roam'),
               LOCALAPPDATA=str(tmp_path/'local'))
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, '-B', str(root/'tests/qt_settings.py'), str(tmp_path)],
                         cwd=root, env=env, capture_output=True, encoding='utf8', timeout=40)
    assert run.returncode == 0, (run.stdout, run.stderr)
    assert 'UI checks passed' in run.stdout


def test_offline_first_use_and_reconnected_portraits_ui(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QUICK_BACKEND='software',
               DADAN_OFFLINE='1', PYTHONUTF8='1', APPDATA=str(tmp_path/'roam'),
               LOCALAPPDATA=str(tmp_path/'local'))
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([sys.executable, '-B', str(root/'tests/qt_portraits.py'), str(tmp_path)],
                         cwd=root, env=env, capture_output=True, encoding='utf8', timeout=40)
    assert run.returncode == 0, (run.stdout, run.stderr)
    assert 'pixel checks passed' in run.stdout
