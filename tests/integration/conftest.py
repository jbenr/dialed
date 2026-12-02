"""Fixtures for live tests. These put real overlays on the real desktop.

Run them explicitly, on Windows, with nothing important happening on screen:

    python -m pytest tests/integration

A watchdog terminates the process if a run hangs, so overlays can never be stranded.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes as w
from dataclasses import replace
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("live tests need Windows", allow_module_level=True)

from deep_focus.platform.windows.dpi import enable_per_monitor_v2

enable_per_monitor_v2()

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from deep_focus.config.models import Config  # noqa: E402
from deep_focus.core import focus_manager  # noqa: E402
from deep_focus.core.focus_manager import FocusManager  # noqa: E402
from deep_focus.geometry import Rect  # noqa: E402
from deep_focus.overlays.manager import OverlayManager  # noqa: E402
from deep_focus.platform.windows import api, windows  # noqa: E402
from deep_focus.platform.windows import monitors as monitors_module  # noqa: E402
from deep_focus.platform.windows.monitors import enumerate_monitors  # noqa: E402

WATCHDOG_SECONDS = 540


def pytest_addoption(parser):
    parser.addoption(
        "--split-monitors",
        type=int,
        default=1,
        help="treat every display as this many side-by-side monitors (a simulation)",
    )


def split(monitors, parts):
    result = []
    for m in monitors:
        width = m.bounds.width // parts
        for i in range(parts):
            left = m.bounds.left + i * width
            bounds = Rect(left, m.bounds.top, left + width, m.bounds.bottom)
            result.append(
                replace(
                    m,
                    id=f"{m.id}#{i}",
                    name=f"{m.name} part {i + 1}",
                    bounds=bounds,
                    work_area=bounds.intersect(m.work_area),
                    primary=m.primary and i == 0,
                )
            )
    return result


def pytest_configure(config):
    parts = config.getoption("--split-monitors")
    if parts > 1:
        original = enumerate_monitors

        def simulated():
            return split(original(), parts)

        globals()["enumerate_monitors"] = simulated
        for module in (monitors_module, focus_manager):
            module.enumerate_monitors = simulated
        os.environ["DEEP_FOCUS_TEST_SPLIT"] = str(parts)


@pytest.fixture(scope="session", autouse=True)
def watchdog():
    timer = threading.Timer(WATCHDOG_SECONDS, lambda: os._exit(99))
    timer.daemon = True
    timer.start()
    yield
    timer.cancel()


@pytest.fixture(autouse=True)
def enough_monitors(request):
    marker = request.node.get_closest_marker("monitors")
    if marker and len(enumerate_monitors()) < marker.args[0]:
        pytest.skip(f"needs {marker.args[0]} monitors")


@pytest.fixture(scope="session")
def qt():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def wait(qt):
    def _wait(seconds: float):
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    return _wait


@pytest.fixture
def wait_until(wait):
    def _wait_until(condition, timeout=3.0):
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if condition():
                return True
            wait(0.02)
        return bool(condition())

    return _wait_until


class Screen:
    """Reads single screen pixels."""

    def __init__(self):
        self._dc = api.GetDC(None)

    def pixel(self, x: int, y: int) -> tuple[int, int, int]:
        c = api.GetPixel(self._dc, x, y)
        return c & 255, c >> 8 & 255, c >> 16 & 255

    def close(self):
        api.ReleaseDC(None, self._dc)


@pytest.fixture
def screen():
    s = Screen()
    yield s
    s.close()


def hit(x: int, y: int) -> int:
    """Top-level window that a mouse click at this point would reach."""
    hwnd = api.WindowFromPoint(w.POINT(x, y))
    return api.GetAncestor(hwnd, api.GA_ROOT) or hwnd


class Target:
    """Remote control for target_app.py."""

    def __init__(self):
        self._process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("target_app.py"))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.handles: dict[str, int] = {}

    def call(self, op: str, **kwargs):
        self.send(op, **kwargs)
        return self.receive()

    def send(self, op: str, **kwargs):
        self._process.stdin.write(json.dumps({"op": op, **kwargs}) + "\n")
        self._process.stdin.flush()

    def receive(self):
        reply = json.loads(self._process.stdout.readline())
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["ok"]

    def create(self, name, rect, color, **kwargs):
        x, y, width, height = rect
        hwnd = self.call(
            "create", name=name, x=x, y=y, width=width, height=height, color=color, **kwargs
        )
        self.handles[name] = hwnd
        return hwnd

    def kill(self):
        self._process.kill()

    def close(self):
        if self._process.poll() is None:
            self._process.stdin.close()
            try:
                self._process.wait(3)
            except subprocess.TimeoutExpired:
                self._process.kill()


@pytest.fixture
def target():
    t = Target()
    yield t
    t.close()


@pytest.fixture
def bystander():
    """A second, unrelated application process."""
    t = Target()
    yield t
    t.close()


@pytest.fixture
def monitors():
    return enumerate_monitors()


@pytest.fixture
def foreground(monkeypatch):
    """Pretend a window has the foreground.

    A background test process is not allowed to take the real foreground, and doing so
    would interrupt whoever is using the machine. Tests of the actual foreground events
    are part of the manual checklist.
    """
    state = {"hwnd": None}
    monkeypatch.setattr(windows, "foreground_window", lambda: state["hwnd"])
    monkeypatch.setattr(windows, "activate", lambda hwnd: state.update(hwnd=hwnd) or True)

    def set_foreground(hwnd):
        state["hwnd"] = hwnd

    return set_foreground


@pytest.fixture
def config():
    c = Config()
    c.focus.transition_ms = 250
    return c


@pytest.fixture
def focus(qt, config):
    overlays = OverlayManager(None)
    manager = FocusManager(config, overlays)
    errors = []
    manager.error.connect(errors.append)
    yield manager
    manager.emergency_exit()
    assert errors == []


def overlay_windows() -> list[int]:
    """Visible overlay windows of any Deep Focus process, as the system sees them."""
    return [
        h
        for h in windows.top_level_windows()
        if windows.class_name(h) == "DeepFocusOverlay" and api.IsWindowVisible(h)
    ]


def rect_of(hwnd: int) -> tuple[int, int, int, int]:
    r = w.RECT()
    api.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom
