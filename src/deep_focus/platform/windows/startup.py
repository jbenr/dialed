"""Launch-at-startup registration (current user only, no administrator rights)."""

from __future__ import annotations

import contextlib
import sys
import winreg
from pathlib import Path

from deep_focus import APP_ID

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --startup'
    windowless = Path(sys.executable).with_name("pythonw.exe")
    interpreter = windowless if windowless.exists() else Path(sys.executable)
    return f'"{interpreter}" -m deep_focus --startup'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, APP_ID)[0])
    except OSError:
        return False


def set_enabled(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, access=winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, command())
            return
        with contextlib.suppress(FileNotFoundError):
            winreg.DeleteValue(key, APP_ID)
