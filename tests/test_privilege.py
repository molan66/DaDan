"""Synthetic UAC dispatch; no real elevation or new process is started."""
import subprocess
from unittest.mock import Mock

import pytest

from dadan import privilege


@pytest.mark.parametrize('frozen',[False,True])
@pytest.mark.parametrize('result',[5,64])
def test_uac_preserves_arguments_and_waits_for_instance_handoff(monkeypatch,tmp_path,frozen,result):
    entry=tmp_path/'有空格的 程序'/'main.py'
    executable=tmp_path/'Python App'/'python.exe'
    shell=Mock()
    shell.ShellExecuteW.return_value=result
    monkeypatch.setattr(privilege.ctypes,'WinDLL',lambda *_args,**_kwargs:shell)
    monkeypatch.setattr(privilege.sys,'frozen',frozen,raising=False)
    monkeypatch.setattr(privilege.sys,'executable',str(executable))
    monkeypatch.setattr(privilege.sys,'argv',[str(entry),'--software','--restart-elevated'])
    assert privilege.restart_elevated() is (result>32)
    expected=([] if frozen else [str(entry.resolve())])+['--software','--restart-elevated']
    shell.ShellExecuteW.assert_called_once_with(
        None,'runas',str(executable),subprocess.list2cmdline(expected),
        str(executable.resolve().parent if frozen else entry.resolve().parent),1)
