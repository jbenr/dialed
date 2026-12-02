"""Focus mode: decides what is lit, dimmed or covered, and keeps that up to date."""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QTimer, Signal

from deep_focus.config.models import Config
from deep_focus.core.planner import (
    InputPolicy,
    LitWindow,
    Role,
    Tracking,
    assign_roles,
    cycle_monitor,
    follow_monitor,
)
from deep_focus.core.state import FocusState, StateMachine
from deep_focus.geometry import Monitor, Rect, largest_overlap
from deep_focus.overlays.manager import OverlayManager
from deep_focus.platform.windows import api, windows
from deep_focus.platform.windows.hooks import Change, WindowEvents
from deep_focus.platform.windows.monitors import enumerate_monitors
from deep_focus.platform.windows.windows import WindowInfo

log = logging.getLogger(__name__)

#: Alt+Tab and window creation produce several foreground events in quick succession.
_FOREGROUND_DEBOUNCE_MS = 60
#: One frame: popups arrive in bursts and each refresh enumerates every window.
_WINDOWS_DEBOUNCE_MS = 16
#: Fallback for anything the event hooks missed.
_RECONCILE_MS = 750
#: Used for a moment when a window moves without events (elevated applications).
_RECONCILE_FAST_MS = 40
_RECONCILE_FAST_FOR = 1.5
#: Attempts to get back above another always-on-top window before leaving it alone.
_MAX_RAISE_ATTEMPTS = 3
#: Spotlight moves within a monitor are quicker than whole-monitor transitions.
_SPOTLIGHT_FACTOR = 0.45
_LIVE_CHANGE_SECONDS = 0.2


class FocusManager(QObject):
    state_changed = Signal(object)  #: FocusState
    active_monitor_changed = Signal()
    error = Signal(str)

    def __init__(self, config: Config, overlays: OverlayManager, parent: QObject | None = None):
        super().__init__(parent)
        self._config = config
        self._overlays = overlays
        self._overlays.settled.connect(self._on_settled)
        self._overlays.failed.connect(self._fail)
        self._machine = StateMachine(lambda _old, new: self.state_changed.emit(new))
        self._monitors: list[Monitor] = []
        self._active_id: str | None = None
        self._target: WindowInfo | None = None
        self._target_pids: set[int] = set()
        self._focus_hwnd: int | None = None  #: the target, or a dialog belonging to it
        self._group: list[tuple[int, bool]] = []  #: (window, lit), bottom to top
        self._lit: list[LitWindow] = []
        self._stale_foreground: int | None = None
        self._companions: set[int] = set()
        self._raise_attempts: dict[int, int] = {}
        self._moved_since_reconcile = False
        self._fast_until = 0.0
        self.last_activation_ms = 0.0

        self._events = WindowEvents(self)
        self._events.changed.connect(self._on_events)
        self._foreground_timer = QTimer(self)
        self._foreground_timer.setSingleShot(True)
        self._foreground_timer.setInterval(_FOREGROUND_DEBOUNCE_MS)
        self._foreground_timer.timeout.connect(self._guard(self._follow_foreground))
        self._windows_timer = QTimer(self)
        self._windows_timer.setSingleShot(True)
        self._windows_timer.setInterval(_WINDOWS_DEBOUNCE_MS)
        self._windows_timer.timeout.connect(self._guard(self._refresh_windows))
        self._reconcile_timer = QTimer(self)
        self._reconcile_timer.setInterval(_RECONCILE_MS)
        self._reconcile_timer.timeout.connect(self._guard(self._reconcile))

    # -- state ----------------------------------------------------------------

    @property
    def state(self) -> FocusState:
        return self._machine.state

    @property
    def engaged(self) -> bool:
        return self._machine.engaged

    @property
    def active_monitor_id(self) -> str | None:
        return self._active_id if self._machine.overlays_visible else None

    @property
    def target(self) -> WindowInfo | None:
        return self._target

    def roles(self) -> dict[str, Role]:
        if not self.engaged:
            return {}
        return {key: stage.role for key, stage in self._overlays.stages.items()}

    # -- commands -------------------------------------------------------------

    def toggle(self) -> None:
        if self.engaged:
            self.deactivate()
        else:
            self.activate()

    def activate(self) -> None:
        if self.engaged or not self._machine.can(FocusState.ENTERING):
            return
        started = time.perf_counter()
        # Captured before any overlay exists. The desktop, the tray menu and our own
        # windows are not applications; in those cases use the frontmost one.
        target = windows.focusable_window(windows.foreground_window())
        if target is None:
            target = windows.topmost_application()
        try:
            self._machine.to(FocusState.ENTERING)
            self._monitors = enumerate_monitors()
            if not self._monitors:
                raise RuntimeError("no monitors are available")
            self._overlays.set_monitors(self._monitors)
            self._raise_attempts.clear()
            self._set_target(target)
            self._active_id = self._initial_monitor(target)
            self._events.start()
            self._reconcile_timer.start(_RECONCILE_MS)
            self._collect_group()
            self._arrange(self._seconds())
            self._overlays.raise_all()
            self._raise_companions()
        except Exception as exc:
            log.exception("Could not enter focus mode")
            self._fail(str(exc))
            return
        self.last_activation_ms = (time.perf_counter() - started) * 1000
        log.info("Focus mode entered in %.1f ms", self.last_activation_ms)
        self.active_monitor_changed.emit()

    def deactivate(self) -> None:
        if not self.engaged:
            return
        self._machine.to(FocusState.EXITING)
        self._stop_tracking()
        self._overlays.fade_out(self._seconds())

    def emergency_exit(self) -> None:
        """Remove every overlay at once, whatever state things are in."""
        try:
            self._stop_tracking()
        finally:
            self._overlays.hide_now()
            self._overlays.clear()
        self._reset()
        if self._machine.state is FocusState.ERROR or self._machine.overlays_visible:
            self._to_disabled()

    def cycle_monitor(self, step: int) -> None:
        if not self.engaged:
            return
        excluded = self._config.monitors.excluded
        monitor = cycle_monitor(self._monitors, self._active_id, step, excluded)
        if monitor is not None and monitor.id != self._active_id:
            self.select_monitor(monitor.id, focus=True)

    def select_monitor(self, monitor_id: str, *, focus: bool) -> None:
        """Make a monitor active and spotlight its frontmost application."""
        monitor = self._monitor(monitor_id)
        if not self.engaged or monitor is None:
            return
        self._set_target(windows.topmost_application(monitor.bounds))
        activated = focus and self._target is not None and windows.activate(self._target.hwnd)
        # Without a newly focused window, the old one must not pull the spotlight back.
        self._stale_foreground = None if activated else windows.foreground_window()
        self._collect_group()
        self._switch_monitor(monitor_id)

    def set_companion(self, hwnd: int, present: bool) -> None:
        """Keep one of our own windows usable above the overlays."""
        if present:
            self._companions.add(hwnd)
            if self._machine.overlays_visible:
                self._raise_companions()
        else:
            self._companions.discard(hwnd)
            self._lower_companion(hwnd)

    def apply_config(self) -> None:
        """Re-read settings while focus mode is running."""
        if not self.engaged:
            return
        if self._config.focus.tracking is Tracking.DYNAMIC:
            self._foreground_timer.start()
        if self._active_id in self._config.monitors.excluded:
            self._active_id = self._initial_monitor(self._target)
        self._collect_group()
        self._arrange(_LIVE_CHANGE_SECONDS)
        self._raise_companions()

    def monitors_changed(self) -> None:
        if not self.engaged:
            if self._machine.overlays_visible:  # mid-exit: just finish
                self.emergency_exit()
            return
        self._guard(self._rebuild_monitors)()

    # -- events ---------------------------------------------------------------

    def _on_events(self, change: Change) -> None:
        if self.engaged:
            self._guard(self._handle_events)(change)

    def _handle_events(self, change: Change) -> None:
        if change & Change.FOREGROUND:
            self._foreground_timer.start()
        if change & Change.WINDOWS and not self._windows_timer.isActive():
            self._windows_timer.start()
        if change & Change.MOVED:
            self._moved_since_reconcile = True
            self._refresh_positions()

    def _follow_foreground(self) -> None:
        """React to the foreground window, once it has stopped changing."""
        if not self.engaged:
            return
        hwnd = windows.foreground_window()
        if hwnd and hwnd == self._stale_foreground:
            return
        info = windows.focusable_window(hwnd)
        if info is None:
            return  # desktop, shell or our own window: keep the current spotlight
        self._stale_foreground = None
        same_application = self._target is not None and info.root == self._target.root
        if not same_application and self._config.focus.tracking is Tracking.LOCKED:
            self._refresh_windows()  # it may now lie in front of the locked window
            return
        if same_application:
            self._focus_hwnd = info.hwnd
            self._refresh_windows()
            return
        monitor = largest_overlap(self._monitors, info.bounds)
        if monitor is not None and monitor.id in self._config.monitors.excluded:
            return  # excluded monitors are free to use without disturbing the spotlight
        self._set_target(info)
        self._collect_group()
        if monitor is not None and monitor.id != self._active_id:
            self._switch_monitor(monitor.id)
        else:
            self._light(self._seconds() * _SPOTLIGHT_FACTOR)

    def _refresh_windows(self) -> None:
        """A window of the focused application appeared, vanished or was replaced."""
        if not self.engaged or not self._check_target():
            return
        self._collect_group()
        self._refresh_positions()

    def _refresh_positions(self) -> None:
        """Hot path while a window is dragged: re-read positions, move the opening."""
        if not self._check_target():
            return
        self._light()
        anchor = self._anchor_bounds()
        monitor = follow_monitor(
            self._monitors, self._active_id, anchor, self._config.monitors.excluded
        )
        if monitor is not None and monitor.id != self._active_id:
            self._switch_monitor(monitor.id)

    def _reconcile(self) -> None:
        if not self.engaged:
            return
        if not self._overlays.healthy:
            raise RuntimeError("an overlay window disappeared")
        before = list(self._lit)
        self._follow_foreground()
        self._refresh_windows()
        if not self.engaged:
            return
        now = time.perf_counter()
        if self._lit != before and not self._moved_since_reconcile:
            self._fast_until = now + _RECONCILE_FAST_FOR
        self._moved_since_reconcile = False
        fast = now < self._fast_until
        interval = _RECONCILE_FAST_MS if fast else _RECONCILE_MS
        if self._reconcile_timer.interval() != interval:
            self._reconcile_timer.setInterval(interval)
        if not fast:
            self._stay_on_top()

    def _on_settled(self) -> None:
        if self._machine.state is FocusState.ENTERING:
            self._machine.to(FocusState.ACTIVE)
        elif self._machine.state is FocusState.EXITING:
            self._overlays.clear()
            self._reset()
            self._to_disabled()

    # -- target and spotlight ---------------------------------------------------

    def _set_target(self, info: WindowInfo | None) -> None:
        if info is None:
            self._target, self._focus_hwnd, self._target_pids = None, None, set()
        else:
            self._focus_hwnd = info.hwnd
            self._target = info if info.root == info.hwnd else windows.describe(info.root)
            self._target_pids = windows.hosted_processes(self._target.hwnd)
            if self._focus_hwnd != self._target.hwnd:
                self._target_pids.add(info.pid)
        self._events.watch_processes(self._target_pids)

    def _check_target(self) -> bool:
        """Handle the target going away. False if there is nothing left to update."""
        if self._target is None or windows.is_alive(self._target.hwnd):
            return True
        if self._config.focus.tracking is Tracking.LOCKED:
            log.info("The locked application closed; leaving focus mode")
            self.deactivate()
            return False
        self._set_target(None)
        self._group = []
        self._light(self._seconds() * _SPOTLIGHT_FACTOR)
        self._foreground_timer.start()
        return False

    def _collect_group(self) -> None:
        """Find the windows belonging to the focused application.

        Popups stacked above the dim layer already show at full brightness, and cutting
        an opening for them would reveal a bright rectangle around their soft shadows.
        Only members underneath the dim layer need an opening.

        With Locked Focus, other applications can come to lie in front of the target. They
        close the opening again wherever they cover it.
        """
        target = self._target
        if target is None:
            self._group = []
            return
        stage = self._overlays.stages.get(self._active_id or "")
        dims = set(stage.dim_handles) if stage else set()
        above, below = [], []
        bucket = above if dims else below
        for hwnd in windows.top_level_windows():
            if hwnd in dims:
                bucket = below
            elif windows.is_shown(hwnd):
                bucket.append(hwnd)
        locked = self._config.focus.tracking is Tracking.LOCKED
        group, pids, in_front = [], set(self._target_pids), True
        for info in map(windows.describe, below):
            if info.bounds.empty:
                continue
            if windows.is_related(target, info, self._target_pids):
                group.append((info.hwnd, True))
            elif locked and in_front and windows.is_opaque_application(info):
                group.append((info.hwnd, False))
                pids.add(info.pid)
            if info.hwnd == target.hwnd:
                in_front = False
        group.reverse()
        if target.hwnd in above:  # an always-on-top application
            group.append((target.hwnd, True))
        self._group = group
        self._events.watch_processes(pids)

    def _lit_windows(self) -> list[LitWindow]:
        return [
            LitWindow(windows.window_bounds(h), windows.has_rounded_corners(h), lit)
            for h, lit in self._group
            if windows.is_alive(h) and windows.is_shown(h)
        ]

    def _light(self, crossfade: float = 0.0) -> None:
        self._lit = self._lit_windows()
        self._overlays.light(self._lit, crossfade)

    def _anchor_bounds(self) -> Rect | None:
        """The window that decides the active monitor: a focused dialog, else the target."""
        for hwnd in (self._focus_hwnd, self._target.hwnd if self._target else None):
            if hwnd and windows.is_alive(hwnd) and windows.is_shown(hwnd):
                return windows.window_bounds(hwnd)
        return None

    # -- monitors ---------------------------------------------------------------

    def _monitor(self, monitor_id: str | None) -> Monitor | None:
        return next((m for m in self._monitors if m.id == monitor_id), None)

    def _initial_monitor(self, target: WindowInfo | None) -> str | None:
        if target is not None:
            monitor = largest_overlap(self._monitors, target.bounds)
        else:
            point = api.w.POINT()
            api.GetCursorPos(point)
            monitor = largest_overlap(self._monitors, Rect.from_size(point.x, point.y, 1, 1))
        return monitor.id if monitor else None

    def _switch_monitor(self, monitor_id: str) -> None:
        self._active_id = monitor_id
        self._arrange(self._seconds())
        self._raise_companions()
        # Which popups need an opening depends on the new monitor's overlays.
        self._windows_timer.start()
        self.active_monitor_changed.emit()

    def _arrange(self, duration: float) -> None:
        """Apply the current roles and spotlight together."""
        focus = self._config.focus
        roles = assign_roles(
            self._monitors, self._active_id, focus.environment, self._config.monitors.excluded
        )
        self._lit = self._lit_windows()
        self._overlays.arrange(
            roles,
            {Role.FOCUSED: focus.background_opacity, Role.DIMMED: focus.inactive_monitor_opacity},
            self._lit,
            duration,
            protected=focus.ambient_input_policy is InputPolicy.PROTECTED,
        )

    def _rebuild_monitors(self) -> None:
        monitors = enumerate_monitors()
        if not monitors:
            return  # every display is asleep; the next change event brings them back
        if monitors != self._monitors:
            self._monitors = monitors
            self._overlays.set_monitors(monitors)
            if self._monitor(self._active_id) is None:
                self._active_id = self._initial_monitor(self._target)
            self._collect_group()
            self._arrange(0.0)
            self.active_monitor_changed.emit()
        self._overlays.raise_all()
        self._raise_companions()

    # -- stacking ---------------------------------------------------------------

    def _stay_on_top(self) -> None:
        """Return above always-on-top windows, such as the taskbar, that got in front."""
        overlays = {h for s in self._overlays.stages.values() for h in s.visible_handles}
        if not overlays or self._popup_open():
            return
        intruders = []
        for hwnd in windows.top_level_windows():
            if hwnd in overlays:
                break
            if hwnd in self._companions or not windows.is_shown(hwnd):
                continue
            info = windows.describe(hwnd)
            if info.pid == windows.OWN_PID or info.bounds.empty:
                continue
            if self._target and windows.is_related(self._target, info, self._target_pids):
                continue
            if not info.ex_style & api.WS_EX_TOPMOST:
                continue
            intruders.append(hwnd)
        self._raise_attempts = {h: n for h, n in self._raise_attempts.items() if h in intruders}
        fresh = [h for h in intruders if self._raise_attempts.get(h, 0) < _MAX_RAISE_ATTEMPTS]
        if not fresh:
            return
        for hwnd in fresh:
            self._raise_attempts[hwnd] = self._raise_attempts.get(hwnd, 0) + 1
        self._overlays.raise_all()
        self._raise_companions()
        self._refresh_windows()

    def _popup_open(self) -> bool:
        """Raising now would cover an open menu, of the application or of our own."""
        from PySide6.QtWidgets import QApplication

        if QApplication.activePopupWidget() is not None:
            return True
        menu = api.FindWindowW(windows.MENU_CLASS, None)
        return bool(menu) and windows.is_shown(menu)

    def _raise_companions(self) -> None:
        flags = api.SWP_NOMOVE | api.SWP_NOSIZE | api.SWP_NOACTIVATE
        for hwnd in self._companions:
            api.SetWindowPos(hwnd, api.HWND_TOPMOST, 0, 0, 0, 0, flags)

    @staticmethod
    def _lower_companion(hwnd: int) -> None:
        if windows.is_alive(hwnd):
            flags = api.SWP_NOMOVE | api.SWP_NOSIZE | api.SWP_NOACTIVATE
            api.SetWindowPos(hwnd, api.HWND_NOTOPMOST, 0, 0, 0, 0, flags)

    # -- lifecycle helpers --------------------------------------------------------

    def _seconds(self) -> float:
        return self._config.focus.transition_ms / 1000

    def _stop_tracking(self) -> None:
        for timer in (self._foreground_timer, self._windows_timer, self._reconcile_timer):
            timer.stop()
        self._events.stop()

    def _reset(self) -> None:
        self._set_target(None)
        self._group, self._lit = [], []
        self._active_id = self._stale_foreground = None
        self._monitors = []
        for hwnd in self._companions:
            self._lower_companion(hwnd)

    def _to_disabled(self) -> None:
        self._machine.to(FocusState.DISABLED)
        self.active_monitor_changed.emit()

    def _fail(self, message: str) -> None:
        """Unrecoverable problem: free the desktop first, then report."""
        if self._machine.can(FocusState.ERROR):
            self._machine.to(FocusState.ERROR)
        self.emergency_exit()
        self.error.emit(message)

    def _guard(self, function):
        """Wrap an event handler so that an unexpected error exits focus mode."""

        def guarded(*args):
            try:
                function(*args)
            except Exception as exc:
                log.exception("Focus tracking failed")
                self._fail(str(exc))

        return guarded
