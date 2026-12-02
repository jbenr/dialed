"""Owns one stage per monitor and drives their transitions."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from deep_focus.core.planner import LitWindow, Role, openings_for
from deep_focus.geometry import Monitor, virtual_bounds
from deep_focus.overlays.stage import MonitorStage, Renderer

log = logging.getLogger(__name__)

_TICK_MS = 8


class OverlayManager(QObject):
    settled = Signal()  #: every transition finished
    failed = Signal(str)

    def __init__(
        self,
        renderer: Renderer | None = None,
        parent: QObject | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ):
        super().__init__(parent)
        self._renderer = renderer
        self._clock = clock
        self._stages: dict[str, MonitorStage] = {}
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(self._tick)

    @property
    def stages(self) -> Mapping[str, MonitorStage]:
        return self._stages

    @property
    def animating(self) -> bool:
        return self._timer.isActive()

    def disable_renderer(self) -> None:
        """Fall back to plain black ambient windows after a graphics failure."""
        self._renderer = None
        for stage in self._stages.values():
            stage.rebuild_ambient()

    def set_monitors(self, monitors: Sequence[Monitor]) -> None:
        """Create, keep or drop stages so that they match the connected monitors."""
        virtual = virtual_bounds(monitors)
        unchanged_layout = all(s.monitor in monitors for s in self._stages.values()) and len(
            self._stages
        ) == len(monitors)
        wanted = {m.id: m for m in monitors}
        for key, stage in list(self._stages.items()):
            if not unchanged_layout or wanted.get(key) != stage.monitor:
                stage.destroy()
                del self._stages[key]
        for monitor in monitors:
            if monitor.id not in self._stages:
                self._stages[monitor.id] = MonitorStage(monitor, virtual, self._renderer)

    def arrange(
        self,
        roles: Mapping[str, Role],
        levels: Mapping[Role, float],
        windows: Sequence[LitWindow],
        duration: float,
        *,
        protected: bool,
    ) -> None:
        """Give every monitor its role, with the openings in place from the first frame."""
        now = self._clock()
        for key, stage in self._stages.items():
            role = roles.get(key, Role.EXCLUDED)
            stage.set_role(role, levels.get(role, 0.0), now, duration, protected=protected)
            if role in (Role.FOCUSED, Role.DIMMED):
                stage.set_openings(openings_for(stage.monitor, windows), now)
        self._start()

    def light(self, windows: Sequence[LitWindow], crossfade: float = 0.0) -> None:
        """Keep these windows bright on every dimmed monitor."""
        now = self._clock()
        for stage in self._stages.values():
            if stage.role in (Role.FOCUSED, Role.DIMMED):
                stage.set_openings(openings_for(stage.monitor, windows), now, crossfade)
        if crossfade > 0:
            self._start()

    def fade_out(self, duration: float) -> None:
        now = self._clock()
        for stage in self._stages.values():
            stage.set_role(Role.CLEAR, 0.0, now, duration, protected=False)
        self._start()

    def raise_all(self) -> None:
        for stage in self._stages.values():
            stage.raise_to_top()

    def hide_now(self) -> None:
        self._timer.stop()
        for stage in self._stages.values():
            stage.hide_now()

    def clear(self) -> None:
        self._timer.stop()
        stages, self._stages = list(self._stages.values()), {}
        for stage in stages:
            stage.destroy()

    @property
    def healthy(self) -> bool:
        return all(stage.healthy for stage in self._stages.values())

    def _start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()
        self._tick()

    def _tick(self) -> None:
        now = self._clock()
        try:
            running = [stage.tick(now) for stage in self._stages.values()]
        except OSError as exc:
            self._timer.stop()
            log.exception("Overlay update failed")
            self.failed.emit(str(exc))
            return
        if not any(running):
            self._timer.stop()
            self.settled.emit()
