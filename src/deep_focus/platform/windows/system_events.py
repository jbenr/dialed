"""System notifications: display changes, session lock, sleep, and single-instance calls."""

from __future__ import annotations

import contextlib
import ctypes
import logging

from PySide6.QtCore import QObject, QTimer, Signal

from deep_focus import APP_ID
from deep_focus.platform.windows import api

log = logging.getLogger(__name__)

MESSAGE_CLASS = f"{APP_ID}Messages"
_SHOW_MESSAGE = f"{APP_ID}.Show"
_MUTEX_NAME = f"Local\\{APP_ID}.SingleInstance"

#: Display changes arrive in bursts while Windows rearranges monitors.
_DISPLAY_DEBOUNCE_MS = 250


class SingleInstance:
    """Holds a named mutex for the lifetime of the process."""

    def __init__(self):
        self._handle = api.CreateMutexW(None, False, _MUTEX_NAME)
        self.acquired = bool(self._handle) and api.last_error() != api.ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._handle:
            api.CloseHandle(self._handle)
            self._handle = None


def notify_running_instance() -> bool:
    """Ask the instance that owns the mutex to show its settings window."""
    hwnd = api.FindWindowW(MESSAGE_CLASS, None)
    if not hwnd:
        return False
    api.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
    return bool(api.PostMessageW(hwnd, api.RegisterWindowMessageW(_SHOW_MESSAGE), 0, 0))


class SystemEvents(QObject):
    displays_changed = Signal()
    session_locked = Signal()
    session_unlocked = Signal()
    suspending = Signal()
    resumed = Signal()
    power_source_changed = Signal()
    show_requested = Signal()
    session_ending = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._show_message = api.RegisterWindowMessageW(_SHOW_MESSAGE)
        self._display_timer = QTimer(self)
        self._display_timer.setSingleShot(True)
        self._display_timer.setInterval(_DISPLAY_DEBOUNCE_MS)
        self._display_timer.timeout.connect(self.displays_changed)
        self._proc = api.WNDPROC(self._window_proc)
        instance = api.GetModuleHandleW(None)
        definition = api.WNDCLASSEXW(
            cbSize=ctypes.sizeof(api.WNDCLASSEXW),
            lpfnWndProc=self._proc,
            hInstance=instance,
            lpszClassName=MESSAGE_CLASS,
        )
        if not api.RegisterClassExW(ctypes.byref(definition)):
            raise api.winerror("RegisterClassEx")
        # A hidden top-level window: message-only windows do not receive broadcasts.
        self.hwnd = api.CreateWindowExW(
            api.WS_EX_TOOLWINDOW, MESSAGE_CLASS, APP_ID, api.WS_POPUP,
            0, 0, 0, 0, None, None, instance, None,
        )  # fmt: skip
        if not self.hwnd:
            raise api.winerror("CreateWindowEx")
        if not api.WTSRegisterSessionNotification(self.hwnd, api.NOTIFY_FOR_THIS_SESSION):
            log.warning("Session lock notifications are unavailable")

    def close(self) -> None:
        self._display_timer.stop()
        if self.hwnd:
            api.WTSUnRegisterSessionNotification(self.hwnd)
            api.DestroyWindow(self.hwnd)
            self.hwnd = None

    def _window_proc(self, hwnd, message, wparam, lparam):
        # This runs on the GUI thread, but possibly inside a nested dispatch, so the
        # signals are posted rather than handled in place.
        with contextlib.suppress(RuntimeError):  # Qt object already gone at shutdown
            signal = self._signal_for(message, wparam)
            if signal is not None:
                QTimer.singleShot(0, signal.emit)
        return api.DefWindowProcW(hwnd, message, wparam, lparam)

    def _signal_for(self, message: int, wparam: int):
        if message in (api.WM_DISPLAYCHANGE, api.WM_DPICHANGED):
            self._display_timer.start()
        elif message == api.WM_WTSSESSION_CHANGE:
            if wparam == api.WTS_SESSION_LOCK:
                return self.session_locked
            if wparam == api.WTS_SESSION_UNLOCK:
                return self.session_unlocked
        elif message == api.WM_POWERBROADCAST:
            if wparam == api.PBT_APMSUSPEND:
                return self.suspending
            if wparam in (api.PBT_APMRESUMEAUTOMATIC, api.PBT_APMRESUMESUSPEND):
                return self.resumed
            if wparam == api.PBT_APMPOWERSTATUSCHANGE:
                return self.power_source_changed
        elif message == api.WM_ENDSESSION and wparam:
            return self.session_ending
        elif message == self._show_message:
            return self.show_requested
        return None


def on_battery() -> bool:
    status = api.SYSTEM_POWER_STATUS()
    return bool(api.GetSystemPowerStatus(ctypes.byref(status))) and status.ACLineStatus == 0
