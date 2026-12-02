"""Smoke test of the packaged executable, if it has been built (scripts/build.ps1)."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest
from conftest import overlay_windows
from test_live_app import environment, press, running, take_foreground, until

from deep_focus.platform.windows import api, windows

EXECUTABLE = Path(__file__).resolve().parents[2] / "dist" / "DeepFocus" / "DeepFocus.exe"


def test_executable(tmp_path, target, monitors):
    if not EXECUTABLE.exists():
        pytest.skip("not built")
    if not until(lambda: not running()):
        pytest.skip("Deep Focus is already running")
    env = environment(tmp_path)
    del env["PYTHONPATH"]
    env["PATH"] = r"C:\Windows\System32;C:\Windows"  # no Python anywhere in sight
    bounds = monitors[0].bounds
    app = target.create("app", (bounds.left + 200, bounds.top + 200, 500, 300), (0, 200, 0))
    previous = api.GetForegroundWindow()
    process = subprocess.Popen([str(EXECUTABLE)], env=env)
    try:
        assert until(running, 15), "did not start"
        time.sleep(1.0)
        if not take_foreground(app):
            pytest.skip("Windows did not allow a foreground change")
        press("toggle")
        assert until(overlay_windows), "hotkey did not enter focus mode"
        owners = {windows.process_and_thread(h)[0] for h in overlay_windows()}
        assert owners == {process.pid}
        time.sleep(1.0)
        press("emergency_exit")
        assert until(lambda: not overlay_windows())
        assert process.poll() is None
        log = (tmp_path / "DeepFocus" / "deep_focus.log").read_text(encoding="utf-8")
        assert "OpenGL" in log, "graphics did not initialise"
        assert "ERROR" not in log and "CRITICAL" not in log, log
    finally:
        process.kill()
        process.wait(5)
        if previous:
            take_foreground(previous)
