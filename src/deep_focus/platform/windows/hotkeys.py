"""Global hotkeys through RegisterHotKey, on a dedicated thread.

Hotkeys get their own message loop so that the emergency exit works even when the GUI
thread does not. Every hotkey is forwarded to the GUI as a signal. For the emergency exit
the thread additionally expects an acknowledgement: if the GUI does not confirm in time
that the overlays are gone, the process is terminated, and Windows destroys the overlays
along with it.
"""

from __future__ import annotations

import ctypes
import logging
import os
import threading
from collections.abc import Mapping
from ctypes import wintypes as w

from PySide6.QtCore import QObject, Signal

from deep_focus.core.hotkey_text import HotkeyError, parse
from deep_focus.platform.windows import api

log = logging.getLogger(__name__)

EMERGENCY = "emergency_exit"
EMERGENCY_TIMEOUT = 1.0
_WM_APPLY = api.WM_APP + 1


class HotkeyService(QObject):
    """Registers named hotkeys. ``pressed`` is emitted with the hotkey's name."""

    pressed = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._requested: dict[str, str] = {}
        self._registered: dict[int, str] = {}
        self._errors: dict[str, str] = {}
        self._applied = threading.Event()
        self._emergency_done = threading.Event()
        self._ready = threading.Event()
        self._thread_id = 0
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(2)

    def stop(self) -> None:
        if self._thread.is_alive():
            api.PostThreadMessageW(self._thread_id, api.WM_QUIT, 0, 0)
            self._thread.join(2)

    def apply(self, hotkeys: Mapping[str, str]) -> dict[str, str]:
        """Replace all registrations. Returns ``{name: reason}`` for each failure."""
        self._requested = dict(hotkeys)
        self._applied.clear()
        api.PostThreadMessageW(self._thread_id, _WM_APPLY, 0, 0)
        if not self._applied.wait(2):
            return dict.fromkeys(hotkeys, "hotkey thread is not responding")
        return dict(self._errors)

    @property
    def errors(self) -> dict[str, str]:
        return dict(self._errors)

    def acknowledge_emergency(self) -> None:
        """Called by the GUI once no overlay is left on screen."""
        self._emergency_done.set()

    # -- hotkey thread --------------------------------------------------------

    def _run(self) -> None:
        message = w.MSG()
        self._thread_id = api.GetCurrentThreadId()
        api.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # create the queue
        self._ready.set()
        while api.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _WM_APPLY:
                self._register_all()
                self._applied.set()
            elif message.message == api.WM_HOTKEY:
                name = self._registered.get(message.wParam)
                if name:
                    self._dispatch(name)
        self._unregister_all()

    def _dispatch(self, name: str) -> None:
        if name != EMERGENCY:
            self.pressed.emit(name)
            return
        self._emergency_done.clear()
        self.pressed.emit(name)
        if not self._emergency_done.wait(EMERGENCY_TIMEOUT):
            log.critical("Emergency exit not acknowledged; terminating to free the desktop")
            logging.shutdown()
            os._exit(3)

    def _register_all(self) -> None:
        self._unregister_all()
        self._errors = {}
        seen: dict[object, str] = {}
        for identifier, (name, text) in enumerate(self._requested.items(), start=1):
            try:
                hotkey = parse(text)
            except HotkeyError as exc:
                self._errors[name] = str(exc)
                continue
            if hotkey in seen:
                self._errors[name] = "already used by another Deep Focus shortcut"
                continue
            seen[hotkey] = name
            modifiers = hotkey.modifiers | api.MOD_NOREPEAT
            if api.RegisterHotKey(None, identifier, modifiers, hotkey.key):
                self._registered[identifier] = name
            elif api.last_error() == api.ERROR_HOTKEY_ALREADY_REGISTERED:
                self._errors[name] = "already in use by Windows or another application"
            else:
                self._errors[name] = ctypes.FormatError(api.last_error()).strip()
        for name, reason in self._errors.items():
            log.warning("Hotkey %s (%s): %s", name, self._requested[name], reason)

    def _unregister_all(self) -> None:
        for identifier in self._registered:
            api.UnregisterHotKey(None, identifier)
        self._registered.clear()
