"""The whole application in its own process, including the ways it can go wrong."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import sysconfig
import time
from ctypes import wintypes as w
from pathlib import Path

import pytest
from conftest import hit, overlay_windows, rect_of

from deep_focus.geometry import spatial_order
from deep_focus.platform.windows import api, windows
from deep_focus.platform.windows.system_events import MESSAGE_CLASS

# Combinations nobody has on a keyboard, so synthetic input cannot collide with anything.
KEYS = {
    "toggle": ("Ctrl+Alt+Shift+F13", 0x7C),
    "emergency_exit": ("Ctrl+Alt+Shift+F14", 0x7D),
    "next_monitor": ("Ctrl+Alt+Shift+F15", 0x7E),
    "previous_monitor": ("Ctrl+Alt+Shift+F16", 0x7F),
    "next_animation": ("Ctrl+Alt+Shift+F17", 0x80),
    "toggle_lock": ("Ctrl+Alt+Shift+F18", 0x81),
}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", w.WORD),
        ("wScan", w.WORD),
        ("dwFlags", w.DWORD),
        ("time", w.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("ki", KEYBDINPUT), ("padding", ctypes.c_ubyte * 8)]


SendInput = api._proto(
    api.user32, "SendInput", w.UINT, w.UINT, ctypes.POINTER(INPUT), ctypes.c_int
)


def press(name: str) -> None:
    """Press a test hotkey through the real input system."""
    sequence = [0x11, 0x12, 0x10, KEYS[name][1]]
    send([(vk, 0) for vk in sequence] + [(vk, 2) for vk in reversed(sequence)])


def send(events: list[tuple[int, int]]) -> None:
    inputs = (INPUT * len(events))()
    for item, (vk, flags) in zip(inputs, events, strict=True):
        item.type = 1
        item.ki = KEYBDINPUT(vk, 0, flags, 0, None)
    assert SendInput(len(events), inputs, ctypes.sizeof(INPUT)) == len(events)


#: The real interpreter: a virtual environment's python.exe is a launcher that starts
#: another process, which would make process ids and kill() inexact.
PYTHON = sys._base_executable


def environment(folder: Path) -> dict[str, str]:
    """Scratch configuration folder, with test hotkeys and short transitions."""
    data = folder / "DeepFocus"
    data.mkdir(parents=True, exist_ok=True)
    (data / "config.json").write_text(
        json.dumps(
            {
                "hotkeys": {name: text for name, (text, _) in KEYS.items()},
                "focus": {"transition_ms": 250},
            }
        )
    )
    source = Path(__file__).resolve().parents[2] / "src"
    paths = os.pathsep.join([str(source), sysconfig.get_path("purelib")])
    return {**os.environ, "LOCALAPPDATA": str(folder), "PYTHONPATH": paths}


def running() -> bool:
    return bool(api.FindWindowW(MESSAGE_CLASS, None))


class App:
    def __init__(self, folder: Path):
        if not until(lambda: not running()):
            pytest.skip("Deep Focus is already running")
        self.process = subprocess.Popen(
            [PYTHON, str(Path(__file__).with_name("hosted_app.py"))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=environment(folder),
        )
        assert self.read() == {"ready": True}

    def read(self):
        return json.loads(self.process.stdout.readline())

    def call(self, op, **kwargs):
        self.process.stdin.write(json.dumps({"op": op, **kwargs}) + "\n")
        self.process.stdin.flush()
        return self.read()

    def state(self):
        return self.call("state")

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(5)


def until(condition, timeout=3.0):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        if condition():
            return True
        time.sleep(0.02)
    return bool(condition())


@pytest.fixture
def app(tmp_path):
    a = App(tmp_path)
    yield a
    a.close()


@pytest.fixture
def scene(app, target, monitors):
    """One stand-in application per monitor; the first one has the (pretend) foreground."""
    order = spatial_order(monitors)
    handles = []
    for index, monitor in enumerate(order):
        x, y = monitor.bounds.left + 200, monitor.bounds.top + 200
        handles.append(target.create(f"app{index}", (x, y, 500, 300), (0, 200, 0)))
    app.call("foreground", hwnd=handles[0])
    time.sleep(0.3)
    return order, handles


def activate(app):
    app.call("toggle")
    assert until(lambda: app.state()["state"] == "active")


@pytest.mark.monitors(2)
def test_real_hotkeys(app, scene):
    order, _ = scene
    assert app.state()["errors"] == {}
    press("toggle")
    assert until(lambda: app.state()["state"] == "active")
    assert app.state()["active"] == order[0].id
    press("next_monitor")
    assert until(lambda: app.state()["active"] == order[1].id)
    press("previous_monitor")
    assert until(lambda: app.state()["active"] == order[0].id)
    press("next_animation")
    assert until(lambda: app.state()["animation"] == "waves")
    press("toggle_lock")
    assert until(lambda: app.state()["tracking"] == "locked")
    press("toggle")
    assert until(lambda: app.state()["state"] == "disabled")
    assert overlay_windows() == []


def test_emergency_hotkey_latency(app, scene, capsys):
    activate(app)
    assert overlay_windows()
    started = time.perf_counter()
    press("emergency_exit")
    assert until(lambda: not overlay_windows(), 1.0)
    elapsed = (time.perf_counter() - started) * 1000
    with capsys.disabled():
        print(f"\n  emergency exit, key press to clear desktop: {elapsed:.0f} ms")
    assert elapsed < 100
    assert app.process.poll() is None, "a healthy application keeps running"
    assert app.state()["state"] == "disabled"


def test_emergency_exit_frees_the_desktop_when_the_application_hangs(app, scene):
    activate(app)
    app.call("hang")
    time.sleep(0.2)
    assert overlay_windows()
    press("emergency_exit")
    assert until(lambda: not overlay_windows(), 3.0), "overlays survived a hang"
    assert app.process.wait(3) == 3


def test_forced_termination_removes_overlays(app, scene):
    activate(app)
    assert overlay_windows()
    app.process.kill()
    assert until(lambda: not overlay_windows(), 2.0)


def test_unhandled_exception_leaves_focus_mode(app, scene):
    activate(app)
    app.call("raise")
    assert until(lambda: app.state()["state"] == "disabled")
    assert overlay_windows() == []


def test_quit_while_active_cleans_up(app, scene):
    activate(app)
    app.call("quit")
    assert app.process.wait(5) == 0
    assert overlay_windows() == []


def test_single_instance(tmp_path):
    if not until(lambda: not running()):
        pytest.skip("Deep Focus is already running")
    command, env = [PYTHON, "-m", "deep_focus"], environment(tmp_path)

    def settings_open():
        return any(
            windows.title(h) == "Deep Focus Settings" and api.IsWindowVisible(h)
            for h in windows.top_level_windows()
        )

    first = subprocess.Popen(command, env=env, stderr=subprocess.DEVNULL)
    try:
        assert until(running, 10)
        time.sleep(0.5)
        assert not settings_open() and overlay_windows() == [], "must start quietly"
        second = subprocess.Popen(command, env=env, stderr=subprocess.DEVNULL)
        assert second.wait(10) == 0, "the second instance must leave"
        assert until(settings_open, 5), "and make the first one show its settings"
        assert first.poll() is None
    finally:
        first.kill()
        first.wait(5)


def test_settings_stay_usable_during_focus(app, scene, screen):
    order, handles = scene
    activate(app)
    settings = app.call("settings")["hwnd"]
    assert until(lambda: api.IsWindowVisible(settings))
    time.sleep(1.2)  # several reconciliation passes
    left, top, right, bottom = rect_of(settings)
    x, y = (left + right) // 2, (top + bottom) // 2
    monitor = order[0]
    assert monitor.bounds.contains_point(x, y), "must open on the active monitor"
    assert windows.process_and_thread(hit(x, y))[0] == app.process.pid
    assert hit(x, y) == settings, "must not be under an overlay"
    above = windows.top_level_windows()
    overlays_on_monitor = [
        h for h in overlay_windows() if rect_of(h)[:2] == (monitor.bounds.left, monitor.bounds.top)
    ]
    assert all(above.index(settings) < above.index(h) for h in overlays_on_monitor)
    app.call("close_settings")
    state = app.state()
    assert state["state"] == "active" and state["target"] == handles[0]


def take_foreground(hwnd: int) -> bool:
    """Receiving a hotkey entitles a process to change the foreground window."""
    identifier, modifiers = 77, api.MOD_CONTROL | api.MOD_ALT | api.MOD_SHIFT
    assert api.RegisterHotKey(None, identifier, modifiers, 0x87)  # F24
    try:
        sequence = [0x11, 0x12, 0x10, 0x87]
        send([(vk, 0) for vk in sequence] + [(vk, 2) for vk in reversed(sequence)])
        message = w.MSG()
        if not until(
            lambda: api.PeekMessageW(
                ctypes.byref(message), None, api.WM_HOTKEY, api.WM_HOTKEY, api.PM_REMOVE
            )
        ):
            return False
        api.SetForegroundWindow(hwnd)
        return until(lambda: api.GetForegroundWindow() == hwnd, 1.0)
    finally:
        api.UnregisterHotKey(None, identifier)


@pytest.mark.monitors(2)
def test_real_foreground_events(app, target, monitors):
    """Genuine foreground changes drive the spotlight. Briefly takes the real foreground."""
    order = spatial_order(monitors)
    handles = []
    for index, monitor in enumerate(order[:2]):
        x, y = monitor.bounds.left + 200, monitor.bounds.top + 200
        handles.append(target.create(f"app{index}", (x, y, 500, 300), (0, 200, 0)))
    previous = api.GetForegroundWindow()
    try:
        if not take_foreground(handles[0]):
            pytest.skip("Windows did not allow a foreground change")
        press("toggle")
        assert until(lambda: app.state()["state"] == "active")
        assert app.state()["target"] == handles[0]
        assert app.state()["active"] == order[0].id
        started = time.perf_counter()
        assert take_foreground(handles[1])
        assert until(lambda: app.state()["target"] == handles[1], 0.5), (
            "must follow through events, faster than the reconciliation timer"
        )
        assert time.perf_counter() - started < 0.7
        assert app.state()["active"] == order[1].id
        press("previous_monitor")  # cycling gives the other application the focus
        assert until(lambda: api.GetForegroundWindow() == handles[0])
        assert app.state()["target"] == handles[0]
    finally:
        app.close()
        if previous:
            take_foreground(previous)
