"""WinEvent tracking.

Callbacks are out-of-context: Windows queues them to the thread that installed the hook
and they run while that thread pumps messages. They only coalesce what happened and
schedule one flush on the Qt event loop; no window is ever touched from inside a callback.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from enum import Flag, auto

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from deep_focus.platform.windows import api

log = logging.getLogger(__name__)


class Change(Flag):
    NONE = 0
    FOREGROUND = auto()  #: another window may have become the foreground window
    MOVED = auto()  #: a tracked window moved or resized
    WINDOWS = auto()  #: a tracked process showed, hid or destroyed a window


_GLOBAL_RANGES = (
    (api.EVENT_SYSTEM_FOREGROUND, api.EVENT_SYSTEM_FOREGROUND),
    (api.EVENT_SYSTEM_MINIMIZESTART, api.EVENT_SYSTEM_MINIMIZEEND),
)
#: Scoped to the focused application's processes: system-wide, location changes would
#: fire for every cursor and caret movement.
_PROCESS_RANGES = (
    (api.EVENT_SYSTEM_MOVESIZEEND, api.EVENT_SYSTEM_MOVESIZEEND),
    (api.EVENT_OBJECT_DESTROY, api.EVENT_OBJECT_HIDE),
    (api.EVENT_OBJECT_LOCATIONCHANGE, api.EVENT_OBJECT_LOCATIONCHANGE),
    (api.EVENT_OBJECT_CLOAKED, api.EVENT_OBJECT_UNCLOAKED),
)


class WindowEvents(QObject):
    """Coalesced window events, delivered on the Qt thread."""

    changed = Signal(object)  #: Change flags

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._callback = api.WINEVENTPROC(self._on_event)  # must outlive the hooks
        self._global_hooks: list[int] = []
        self._process_hooks: list[int] = []
        self._pids: frozenset[int] = frozenset()
        self._pending = Change.NONE
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._flush_timer.setInterval(0)
        self._flush_timer.timeout.connect(self._flush)

    def start(self) -> None:
        if self._global_hooks:
            return
        for low, high in _GLOBAL_RANGES:
            self._global_hooks.append(self._install(low, high, 0))

    def watch_processes(self, pids: Iterable[int]) -> None:
        """Follow movement and popups of exactly these processes."""
        pids = frozenset(p for p in pids if p)
        if pids == self._pids:
            return
        self._unhook(self._process_hooks)
        self._pids = pids
        for pid in pids:
            for low, high in _PROCESS_RANGES:
                try:
                    self._process_hooks.append(self._install(low, high, pid))
                except OSError as exc:
                    # Protected or already-exited process; the reconciliation timer
                    # still follows the window, only less promptly.
                    log.debug("Cannot hook process %s: %s", pid, exc)

    def stop(self) -> None:
        self._flush_timer.stop()
        self._unhook(self._process_hooks)
        self._unhook(self._global_hooks)
        self._pids = frozenset()
        self._pending = Change.NONE

    @property
    def active(self) -> bool:
        return bool(self._global_hooks)

    def _install(self, low: int, high: int, pid: int) -> int:
        flags = api.WINEVENT_OUTOFCONTEXT | api.WINEVENT_SKIPOWNPROCESS
        hook = api.SetWinEventHook(low, high, None, self._callback, pid, 0, flags)
        if not hook:
            raise api.winerror("SetWinEventHook")
        return hook

    @staticmethod
    def _unhook(hooks: list[int]) -> None:
        while hooks:
            api.UnhookWinEvent(hooks.pop())

    def _on_event(self, _hook, event, hwnd, object_id, child_id, _thread, _time) -> None:
        if object_id != api.OBJID_WINDOW or child_id != api.CHILDID_SELF or not hwnd:
            return
        root = api.GetAncestor(hwnd, api.GA_ROOT)
        if root and root != hwnd:
            return  # a control inside a window; a destroyed window reports no root
        if event in (
            api.EVENT_SYSTEM_FOREGROUND,
            api.EVENT_SYSTEM_MINIMIZESTART,
            api.EVENT_SYSTEM_MINIMIZEEND,
        ):
            self._pending |= Change.FOREGROUND
        elif event in (api.EVENT_OBJECT_LOCATIONCHANGE, api.EVENT_SYSTEM_MOVESIZEEND):
            self._pending |= Change.MOVED
        else:
            self._pending |= Change.WINDOWS
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush(self) -> None:
        pending, self._pending = self._pending, Change.NONE
        if pending:
            self.changed.emit(pending)
