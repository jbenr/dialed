"""Interruptible sub-millisecond waiting for the render thread.

``threading`` timeouts follow the 15.6 ms system tick, too coarse to pace frames, and
``time.sleep`` cannot be interrupted. A high-resolution waitable timer plus an event gives
both without raising the timer resolution of the whole system.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

from deep_focus.platform.windows import api

_HIGH_RESOLUTION = 0x2
_TIMER_ALL_ACCESS = 0x1F0003
_INFINITE = 0xFFFFFFFF

_CreateEventW = api._proto(
    api.kernel32, "CreateEventW", w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR
)
_SetEvent = api._proto(api.kernel32, "SetEvent", w.BOOL, w.HANDLE)
_CreateWaitableTimerExW = api._proto(
    api.kernel32, "CreateWaitableTimerExW", w.HANDLE, w.LPVOID, w.LPCWSTR, w.DWORD, w.DWORD
)
_SetWaitableTimer = api._proto(
    api.kernel32,
    "SetWaitableTimer",
    w.BOOL,
    *(w.HANDLE, ctypes.POINTER(w.LARGE_INTEGER), w.LONG, w.LPVOID, w.LPVOID, w.BOOL),
)
_WaitForMultipleObjects = api._proto(
    api.kernel32,
    "WaitForMultipleObjects",
    w.DWORD,
    *(w.DWORD, ctypes.POINTER(w.HANDLE), w.BOOL, w.DWORD),
)


class Waiter:
    def __init__(self):
        self._event = _CreateEventW(None, False, False, None)  # auto-reset
        timer = _CreateWaitableTimerExW(None, None, _HIGH_RESOLUTION, _TIMER_ALL_ACCESS)
        # The high-resolution flag needs Windows 10 1803; older builds get a normal timer.
        self._timer = timer or _CreateWaitableTimerExW(None, None, 0, _TIMER_ALL_ACCESS)
        if not self._event or not self._timer:
            raise api.winerror("creating wait objects")
        self._handles = (w.HANDLE * 2)(self._event, self._timer)

    def wake(self) -> None:
        """End the current (or next) wait. Safe from any thread."""
        if self._event:
            _SetEvent(self._event)

    def wait(self, seconds: float | None) -> bool:
        """Wait for a wake-up or a timeout (``None``: forever). True if woken."""
        if seconds is None:
            return _WaitForMultipleObjects(1, self._handles, False, _INFINITE) == 0
        due = w.LARGE_INTEGER(-max(1, int(seconds * 10_000_000)))  # relative, 100 ns units
        _SetWaitableTimer(self._timer, ctypes.byref(due), 0, None, None, False)
        return _WaitForMultipleObjects(2, self._handles, False, _INFINITE) == 0

    def close(self) -> None:
        for handle in (self._event, self._timer):
            api.CloseHandle(handle)
        self._event = self._timer = None
