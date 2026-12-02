"""The render thread.

One thread owns the only OpenGL context and draws every target in turn. The GUI thread
talks to it exclusively through a command queue. When nothing needs drawing, the thread
blocks on an event and consumes no CPU or GPU at all.
"""

from __future__ import annotations

import ctypes
import logging
import random
import threading
import time
from collections import deque
from collections.abc import Callable
from ctypes import wintypes as w
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal

from deep_focus.geometry import Rect
from deep_focus.platform.windows import api
from deep_focus.platform.windows.waiter import Waiter
from deep_focus.rendering import gl, palettes
from deep_focus.rendering.offscreen import create_hidden_window
from deep_focus.rendering.pipeline import Buffers, Layer, Pipeline
from deep_focus.rendering.quality import QualityGovernor, next_deadline
from deep_focus.rendering.registry import BLACK, Animation, Registry
from deep_focus.rendering.uniforms import Look, View, view_for

log = logging.getLogger(__name__)

#: Settings changes ease in over roughly this long.
_EASE_SECONDS = 0.35
_QUERIES = 4
_REMOVE_TIMEOUT = 0.5


@dataclass(frozen=True, slots=True)
class EngineSettings:
    animation: str = "deep_space"
    speed: float = 0.35
    brightness: float = 0.25
    intensity: float = 0.40
    palette: str = palettes.DEFAULT_PALETTE
    continuous: bool = True
    fps: int = 30
    scale: float = 0.75
    adaptive: bool = True
    transition: float = 0.8
    #: monitor id -> (animation id or None, brightness or None)
    overrides: dict[str, tuple[str | None, float | None]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EngineStats:
    frames: int = 0
    gpu_ms: float = 0.0  #: smoothed GPU time per frame, all targets together
    cpu_ms: float = 0.0  #: smoothed time spent issuing a frame
    late: int = 0
    quality: float = 1.0
    targets: int = 0


@dataclass
class _Target:
    key: str
    hwnd: int
    bounds: Rect
    virtual: Rect
    dc: int
    buffers: Buffers
    queries: list[int]
    preview: bool = False
    visible: bool = False
    size: tuple[int, int] = (0, 0)
    current: Animation = BLACK
    previous: Animation | None = None
    fade: float = 1.0
    look: Look = field(default_factory=Look)
    started: bool = False
    settled: bool = False
    view: View | None = None
    view_mode: bool | None = None
    pending: deque = field(default_factory=deque)
    gpu_seconds: float = 0.0


class RenderEngine(QObject):
    failed = Signal(str)  #: graphics are unusable; ambient monitors must stay black
    shader_failed = Signal(str, str)  #: animation name, compiler message

    def __init__(self, registry: Registry, parent: QObject | None = None):
        super().__init__(parent)
        self._registry = registry
        self._settings = EngineSettings()
        self._commands: deque[Callable[[], None]] = deque()
        self._waiter = Waiter()
        self._thread: threading.Thread | None = None
        self._home: int | None = None
        self._stopping = False
        self._alive = False
        self.stats = EngineStats()

        # Owned by the render thread:
        self._ctx: gl.Context
        self._pipeline: Pipeline
        self._targets: dict[str, _Target] = {}
        self._paused: set[str] = set()
        self._governor = QualityGovernor()
        # Every session starts somewhere else in the universe.
        self._clock = random.uniform(0.0, 20_000.0)
        self._speed = self._settings.speed
        self._reported: set[str] = set()
        self._frames = self._late = 0
        self._gpu = self._cpu = 0.0

    # -- GUI thread -------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return
        # Created here because this thread pumps messages; a top-level window on the
        # render thread would stall system-wide broadcasts.
        self._home = create_hidden_window()
        self._alive = True
        self._thread = threading.Thread(target=self._run, name="render", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stopping = True
        self._waiter.wake()
        self._thread.join(3)
        if self._thread.is_alive():
            log.error("Render thread did not stop")
            return
        self._thread = None
        api.DestroyWindow(self._home)

    def configure(self, settings: EngineSettings) -> None:
        self._post(lambda: self._configure(settings))

    def add_target(
        self, key: str, hwnd: int, bounds: Rect, virtual: Rect, *, preview: bool = False
    ) -> None:
        self._post(lambda: self._add(key, hwnd, bounds, virtual, preview))

    def remove_target(self, key: str) -> None:
        """Detach a window. On return the render thread no longer uses it."""
        if not self._alive:
            return
        done = threading.Event()

        def remove():
            self._remove(key)
            done.set()

        self._post(remove)
        if not done.wait(_REMOVE_TIMEOUT):
            log.warning("Render thread is slow to release %s", key)

    def set_visible(self, key: str, visible: bool) -> None:
        self._post(lambda: self._set_visible(key, visible))

    def pause(self, reason: str, paused: bool) -> None:
        """Suspend rendering while any reason (session lock, sleep) applies."""

        def apply():
            (self._paused.add if paused else self._paused.discard)(reason)

        self._post(apply)

    def _post(self, command: Callable[[], None]) -> None:
        self._commands.append(command)
        self._waiter.wake()

    # -- render thread ------------------------------------------------------------

    def _run(self) -> None:
        try:
            self._ctx = gl.Context(self._home)
            self._ctx.disable_vsync()
            self._pipeline = Pipeline(self._ctx)
            self._drain()
            # Compile ahead of time so the first activation is not delayed.
            self._usable(self._registry.get(self._settings.animation))
            self._loop()
            for key in list(self._targets):
                self._remove(key)
            self._pipeline.delete()
            self._ctx.destroy()
        except Exception as exc:
            log.exception("Rendering stopped")
            self._alive = False
            self._targets.clear()
            self._drain_discarding()
            self.failed.emit(str(exc))
        finally:
            self._alive = False

    def _loop(self) -> None:
        last = time.perf_counter()
        deadline = last
        while not self._stopping:
            self._drain()
            active = [] if self._paused else [t for t in self._targets.values() if t.visible]
            active = [t for t in active if not t.settled]
            if not active or self._stopping:
                self._waiter.wait(None)
                # Time stands still while suspended, so nothing jumps on resume.
                last = deadline = time.perf_counter()
                continue
            now = time.perf_counter()
            interval = 1.0 / self._settings.fps
            if now < deadline:
                self._waiter.wait(deadline - now)
                continue
            late = now - deadline > interval * 0.5
            self._frame(active, min(now - last, 0.1), interval, late)
            last = now
            deadline = next_deadline(deadline, time.perf_counter(), interval)

    def _drain(self) -> None:
        while self._commands:
            self._commands.popleft()()

    def _drain_discarding(self) -> None:
        """Keep honouring removals after a failure; the GUI may be waiting on one."""
        while self._commands:
            try:
                self._commands.popleft()()
            except Exception:  # the context may be gone; nothing useful left to do
                log.debug("Command dropped after graphics failure", exc_info=True)

    def _configure(self, settings: EngineSettings) -> None:
        if not settings.adaptive:
            self._governor.reset()
        self._settings = settings
        for target in self._targets.values():
            target.settled = False

    def _add(self, key: str, hwnd: int, bounds: Rect, virtual: Rect, preview: bool) -> None:
        self._remove(key)
        dc = self._ctx.prepare_window(hwnd)
        self._ctx.make_current(dc)
        self._ctx.disable_vsync()
        queries = [self._ctx.gen(self._ctx.GenQueries) for _ in range(_QUERIES)]
        self._targets[key] = _Target(
            key, hwnd, bounds, virtual, dc, Buffers(self._ctx), queries, preview
        )

    def _remove(self, key: str) -> None:
        target = self._targets.pop(key, None)
        if target is None:
            return
        self._ctx.make_current(None)
        target.buffers.delete()
        for query in target.queries:
            self._ctx.delete(self._ctx.DeleteQueries, query)
        api.ReleaseDC(target.hwnd, target.dc)

    def _set_visible(self, key: str, visible: bool) -> None:
        target = self._targets.get(key)
        if target is not None and target.visible != visible:
            target.visible = visible
            target.settled = False
            if not visible:
                target.started = False

    # -- frames -------------------------------------------------------------------

    def _usable(self, animation: Animation) -> Animation:
        """The animation itself, or black if its shader does not compile."""
        error = self._pipeline.prepare(animation)
        if error is None:
            return animation
        if animation.id not in self._reported:
            self._reported.add(animation.id)
            self.shader_failed.emit(animation.name, error)
        return BLACK

    def _desired(self, target: _Target) -> tuple[Animation, Look]:
        s = self._settings
        name, brightness = (None, None)
        if not target.preview:
            name, brightness = s.overrides.get(target.key, (None, None))
        animation = self._usable(self._registry.get(name or s.animation))
        look = Look(
            s.speed,
            s.brightness if brightness is None else brightness,
            s.intensity,
            palettes.get(s.palette).linear,
        )
        return animation, look

    def _frame(self, targets: list[_Target], elapsed: float, interval: float, late: bool) -> None:
        started = time.perf_counter()
        ease = 1.0 - pow(0.05, elapsed / _EASE_SECONDS)
        self._speed += (self._settings.speed - self._speed) * ease
        self._clock += elapsed * self._speed
        gpu = 0.0
        for target in targets:
            self._draw(target, elapsed, ease)
            gpu += target.gpu_seconds
        self._ctx.check()
        self._frames += 1
        self._late += late
        self._gpu += (gpu - self._gpu) * 0.1
        self._cpu += (time.perf_counter() - started - self._cpu) * 0.1
        if self._settings.adaptive and self._governor.update(gpu, interval, late):
            log.info("Render quality is now %.0f%%", self._governor.factor * 100)
        self.stats = EngineStats(
            self._frames,
            self._gpu * 1000,
            self._cpu * 1000,
            self._late,
            self._governor.factor,
            len(targets),
        )

    def _draw(self, target: _Target, elapsed: float, ease: float) -> None:
        size = self._client_size(target.hwnd)
        if size is None:
            # The window is gone or minimized; its owner will remove it.
            target.settled = True
            return
        animation, look = self._desired(target)
        if not target.started:
            target.started = True
            target.buffers.invalidate()
            target.current, target.previous, target.fade = animation, None, 1.0
            target.look = look
        elif animation is not target.current:
            target.previous, target.current, target.fade = target.current, animation, 0.0
        easing = target.look.approach(look, ease)
        if target.fade < 1.0:
            target.fade = min(1.0, target.fade + elapsed / max(0.05, self._settings.transition))
            if target.fade >= 1.0:
                target.previous = None
        layers = [Layer(target.current, self._smooth(target.fade))]
        if target.previous is not None:
            layers.insert(0, Layer(target.previous, 1.0 - self._smooth(target.fade)))

        if target.view is None or target.view_mode != self._settings.continuous:
            target.view_mode = self._settings.continuous
            target.buffers.invalidate()
            target.view = view_for(
                target.bounds, target.virtual, target.key, self._settings.continuous
            )
        scale = min(1.0, self._settings.scale * self._governor.factor)
        ctx = self._ctx
        ctx.make_current(target.dc)
        timed = self._begin_timer(target)
        self._pipeline.draw(
            target.buffers, 0, size, layers, target.view, target.look, self._clock, scale
        )
        if timed:
            ctx.EndQuery(gl.TIME_ELAPSED)
        ctx.swap(target.dc)
        self._collect_timers(target)

        # A static picture needs no further frames until something changes.
        still = target.current.is_black or (self._settings.speed == 0 and abs(self._speed) < 1e-4)
        target.settled = still and target.fade >= 1.0 and not easing

    @staticmethod
    def _smooth(t: float) -> float:
        return t * t * (3.0 - 2.0 * t)

    @staticmethod
    def _client_size(hwnd: int) -> tuple[int, int] | None:
        rect = w.RECT()
        if not api.GetClientRect(hwnd, ctypes.byref(rect)) or not rect.right or not rect.bottom:
            return None
        return rect.right, rect.bottom

    # -- GPU timing -----------------------------------------------------------------

    def _begin_timer(self, target: _Target) -> bool:
        """Start a timer query if one is free; results are read back a few frames later."""
        if len(target.pending) >= len(target.queries):
            return False
        query = next(q for q in target.queries if q not in target.pending)
        self._ctx.BeginQuery(gl.TIME_ELAPSED, query)
        target.pending.append(query)
        return True

    def _collect_timers(self, target: _Target) -> None:
        ready, value = ctypes.c_uint(), ctypes.c_uint64()
        while target.pending:
            query = target.pending[0]
            self._ctx.GetQueryObjectuiv(query, gl.QUERY_RESULT_AVAILABLE, ctypes.byref(ready))
            if not ready.value:
                return
            self._ctx.GetQueryObjectui64v(query, gl.QUERY_RESULT, ctypes.byref(value))
            target.pending.popleft()
            target.gpu_seconds += (value.value * 1e-9 - target.gpu_seconds) * 0.2
