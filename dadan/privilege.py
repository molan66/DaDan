"""Windows elevation helpers for the automatic champion-selection feature."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
from ctypes import wintypes


def is_admin() -> bool | None:
    """Return the current Windows token's administrator status."""
    if os.name != 'nt':
        return True
    try:
        shell = ctypes.WinDLL('shell32', use_last_error=True)
        shell.IsUserAnAdmin.argtypes = []
        shell.IsUserAnAdmin.restype = wintypes.BOOL
        return bool(shell.IsUserAnAdmin())
    except Exception:
        return None


def restart_elevated() -> bool:
    """Ask UAC to restart this program; never starts a second game client."""
    if os.name != 'nt':
        return False
    try:
        frozen = bool(getattr(sys, 'frozen', False))
        if frozen:
            executable = sys.executable
            arguments = list(sys.argv[1:])
            working_directory = str(Path(executable).resolve().parent)
        else:
            script = Path(sys.argv[0]).resolve()
            executable = sys.executable
            arguments = [str(script), *sys.argv[1:]]
            working_directory = str(script.parent)
        arguments = [arg for arg in arguments if arg != '--restart-elevated']
        arguments.append('--restart-elevated')
        params = subprocess.list2cmdline(arguments)

        shell = ctypes.WinDLL('shell32', use_last_error=True)
        shell.ShellExecuteW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                        wintypes.LPCWSTR, wintypes.LPCWSTR,
                                        wintypes.LPCWSTR, ctypes.c_int]
        shell.ShellExecuteW.restype = ctypes.c_size_t
        result = shell.ShellExecuteW(None, 'runas', executable, params,
                                     working_directory, 1)
        return int(result) > 32
    except Exception:
        return False
