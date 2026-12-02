"""Rendering on the real GPU and the real desktop."""

from __future__ import annotations

import ctypes
import itertools
import time
from ctypes import wintypes as w

import pytest
from conftest import overlay_windows

from deep_focus.core.focus_manager import FocusManager
from deep_focus.core.state import FocusState
from deep_focus.geometry import Rect, spatial_order
from deep_focus.overlays.manager import OverlayManager
from deep_focus.rendering import gl
from deep_focus.rendering.engine import EngineSettings, RenderEngine
from deep_focus.rendering.offscreen import OffscreenRenderer
from deep_focus.rendering.registry import BLACK, Registry, parse


@pytest.fixture(scope="module")
def offscreen():
    renderer = OffscreenRenderer()
    yield renderer
    renderer.close()


ANIMATIONS = [a for a in Registry.discover().animations if not a.is_black]


@pytest.mark.parametrize("animation", ANIMATIONS, ids=lambda a: a.id)
class TestEveryAnimation:
    def mean(self, pixels):
        return sum(pixels[i] for i in range(0, len(pixels), 41) if i % 4 != 3) / (
            len(range(0, len(pixels), 41)) * 0.75
        )

    @pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (3440, 1440)])
    def test_is_dark_at_default_brightness(self, offscreen, animation, size):
        pixels = offscreen.render(animation, Rect.from_size(0, 0, *size))
        assert 0.2 < self.mean(pixels) < 26, "must be dark, but not empty"

    def test_respects_brightness(self, offscreen, animation):
        bounds = Rect.from_size(0, 0, 960, 540)
        low = self.mean(offscreen.render(animation, bounds, brightness=0.1))
        high = self.mean(offscreen.render(animation, bounds, brightness=0.8))
        assert high > low * 1.5

    def test_moves_slowly_without_flashing(self, offscreen, animation):
        bounds = Rect.from_size(0, 0, 640, 360)
        values = [
            self.mean(offscreen.render(animation, bounds, time=500 + i * 0.35 / 30))
            for i in range(60)
        ]
        steps = [abs(b - a) for a, b in itertools.pairwise(values)]
        assert max(steps) < 0.25, "frame-to-frame change in mean brightness"

    def test_stays_valid_after_hours(self, offscreen, animation):
        bounds = Rect.from_size(0, 0, 640, 360)
        for when in (0.0, 12_600.0, 100_000.0):
            assert self.mean(offscreen.render(animation, bounds, time=when)) < 40

    def test_continuous_mode_joins_at_monitor_edges(self, offscreen, animation):
        """Two adjacent monitors must show one uninterrupted picture."""
        virtual = Rect(0, 0, 1280, 400)
        left = offscreen.render(animation, Rect(0, 0, 640, 400), virtual=virtual, scale=1.0)
        right = offscreen.render(animation, Rect(640, 0, 1280, 400), virtual=virtual, scale=1.0)
        row = 640 * 4
        total = 0
        for y in range(0, 400, 4):
            a = left[y * row + row - 4 : y * row + row - 1]
            b = right[y * row : y * row + 3]
            total += sum(abs(p - q) for p, q in zip(a, b, strict=True)) / 3
        assert total / 100 < 4.0

    def test_independent_mode_differs_per_monitor(self, offscreen, animation):
        a = offscreen.render(animation, Rect(0, 0, 320, 180), continuous=False)
        b = offscreen.render(animation, Rect(0, 0, 320, 180), continuous=True)
        assert a != b


def test_shader_errors_are_reported_with_file_lines(offscreen):
    broken = parse("broken", "vec3 scene(vec2 p) {\n  return nonsense;\n}")
    error = offscreen.pipeline.prepare(broken)
    assert error and "nonsense" in error
    assert offscreen.pipeline.prepare(broken) == error  # cached, not recompiled


@pytest.fixture
def engine(qt):
    e = RenderEngine(Registry.discover())
    e.start()
    yield e
    e.stop()


@pytest.fixture
def live(qt, engine, config, target, monitors, foreground):
    """Focus mode with real rendering around a stand-in application."""
    config.focus.transition_ms = 300
    monitor = spatial_order(monitors)[0]
    x = monitor.bounds.left + 300
    y = monitor.bounds.top + 300
    app = target.create("app", (x, y, 500, 300), (0, 200, 0))
    foreground(app)
    manager = FocusManager(config, OverlayManager(engine))
    errors = []
    manager.error.connect(errors.append)
    time.sleep(0.4)
    yield manager, monitor
    manager.emergency_exit()
    assert errors == []


def sample(screen, monitor, step=90):
    b = monitor.bounds
    return [
        screen.pixel(x, y)
        for x in range(b.left + 20, b.right, step)
        for y in range(b.top + 20, b.bottom, step)
    ]


@pytest.mark.monitors(2)
def test_animation_reaches_the_screen(live, engine, monitors, wait, wait_until, screen):
    manager, monitor = live
    engine.configure(EngineSettings(brightness=1.0, transition=0.2))
    manager.activate()
    assert wait_until(lambda: manager.state is FocusState.ACTIVE)
    wait(0.5)
    for other in monitors:
        if other.id == monitor.id:
            continue
        pixels = sample(screen, other)
        assert any(max(p) > 0 for p in pixels), "animation is not visible"
        assert sum(max(p) for p in pixels) / len(pixels) < 80, "must remain dark"


@pytest.mark.monitors(2)
def test_suspends_when_idle(live, engine, wait, wait_until):
    manager, _ = live
    wait(0.3)
    assert engine.stats.frames == 0, "must not render before activation"
    manager.activate()
    assert wait_until(lambda: engine.stats.frames > 10)
    manager.deactivate()
    assert wait_until(lambda: manager.state is FocusState.DISABLED)
    wait(0.1)
    frames = engine.stats.frames
    wait(0.5)
    assert engine.stats.frames == frames, "must not render after deactivation"


@pytest.mark.monitors(2)
def test_pure_black_stops_rendering(live, engine, wait, wait_until):
    manager, _ = live
    engine.configure(EngineSettings(animation=BLACK.id, transition=0.1))
    manager.activate()
    wait(0.6)
    frames = engine.stats.frames
    wait(0.5)
    assert engine.stats.frames == frames
    engine.configure(EngineSettings(animation="deep_space", transition=0.1))
    assert wait_until(lambda: engine.stats.frames > frames + 5), "must resume"


@pytest.mark.monitors(2)
def test_session_lock_pauses(live, engine, wait, wait_until):
    manager, _ = live
    manager.activate()
    assert wait_until(lambda: engine.stats.frames > 10)
    engine.pause("lock", True)
    wait(0.1)
    frames = engine.stats.frames
    wait(0.4)
    assert engine.stats.frames == frames
    engine.pause("lock", False)
    assert wait_until(lambda: engine.stats.frames > frames + 5)


@pytest.mark.parametrize("fps", [15, 24, 30, 60])
@pytest.mark.monitors(2)
def test_frame_rate(live, engine, wait, wait_until, fps):
    manager, _ = live
    engine.configure(EngineSettings(fps=fps))
    manager.activate()
    assert wait_until(lambda: engine.stats.frames > 5)
    wait(0.3)
    frames, started = engine.stats.frames, time.perf_counter()
    wait(1.5)
    measured = (engine.stats.frames - frames) / (time.perf_counter() - started)
    assert abs(measured - fps) < fps * 0.12, f"{measured:.1f} fps"


@pytest.mark.monitors(2)
def test_broken_shader_falls_back_to_black(qt, config, target, monitors, foreground, wait, screen):
    good = Registry.discover()
    broken = parse("broken", "vec3 scene(vec2 p) { return oops; }")
    engine = RenderEngine(Registry([*good.animations, broken]))
    reports = []
    engine.shader_failed.connect(lambda name, message: reports.append((name, message)))
    engine.configure(EngineSettings(animation="broken"))
    engine.start()
    monitor = spatial_order(monitors)[0]
    app = target.create(
        "app", (monitor.bounds.left + 300, monitor.bounds.top + 300, 400, 300), (0, 200, 0)
    )
    foreground(app)
    config.focus.transition_ms = 100
    manager = FocusManager(config, OverlayManager(engine))
    try:
        manager.activate()
        wait(0.7)
        other = next(m for m in monitors if m.id != monitor.id)
        assert set(sample(screen, other)) == {(0, 0, 0)}
        assert len(reports) == 1 and "oops" in reports[0][1]
    finally:
        manager.emergency_exit()
        engine.stop()


@pytest.mark.monitors(2)
def test_graphics_failure_falls_back_to_black(
    qt, config, target, monitors, foreground, wait, wait_until, screen, monkeypatch
):
    engine = RenderEngine(Registry.discover())
    overlays = OverlayManager(engine)
    failures = []
    engine.failed.connect(lambda m: (failures.append(m), overlays.disable_renderer()))
    engine.start()
    monitor = spatial_order(monitors)[0]
    app = target.create(
        "app", (monitor.bounds.left + 300, monitor.bounds.top + 300, 400, 300), (0, 200, 0)
    )
    foreground(app)
    config.focus.transition_ms = 100
    manager = FocusManager(config, overlays)
    try:
        manager.activate()
        assert wait_until(lambda: engine.stats.frames > 5)

        def lost(self):
            raise gl.GraphicsError("simulated device loss")

        monkeypatch.setattr(gl.Context, "check", lost)
        assert wait_until(lambda: failures)
        wait(0.4)
        other = next(m for m in monitors if m.id != monitor.id)
        assert set(sample(screen, other)) == {(0, 0, 0)}
        assert manager.engaged, "focus mode itself keeps working"
        manager.deactivate()
        assert wait_until(lambda: manager.state is FocusState.DISABLED)
        assert overlay_windows() == []
    finally:
        manager.emergency_exit()
        engine.stop()


def test_repeated_activation_does_not_leak(live, engine, wait, wait_until):
    manager, _ = live
    user32 = ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = w.HANDLE
    user32.GetGuiResources.argtypes = [w.HANDLE, w.DWORD]

    def resources():
        process = kernel32.GetCurrentProcess()
        return user32.GetGuiResources(process, 0), user32.GetGuiResources(process, 1)

    manager._config.focus.transition_ms = 40
    baseline = None
    for i in range(12):
        manager.activate()
        wait(0.12)
        manager.deactivate()
        assert wait_until(lambda: manager.state is FocusState.DISABLED)
        if i == 3:
            baseline = resources()
    after = resources()
    assert after[0] <= baseline[0] + 4 and after[1] <= baseline[1] + 4, (baseline, after)
