"""Queries about other applications' windows. Everything here is read-only.

The single exception is :func:`activate`, used when the user explicitly cycles the active
monitor: it gives a window the keyboard focus but never moves, sizes or restacks it.
"""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Iterable
from ctypes import wintypes as w
from dataclasses import dataclass

from deep_focus.geometry import Rect
from deep_focus.platform.windows import api

OWN_PID = os.getpid()
WINDOWS_11 = sys.getwindowsversion().build >= 22000

#: Desktop, taskbar and shell surfaces. They receive the foreground constantly (Alt+Tab,
#: Start, tray) but are never something a person is "working in".
SHELL_CLASSES = frozenset(
    {
        "Progman",
        "WorkerW",
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "TopLevelWindowForOverflowXamlIsland",
        "XamlExplorerHostIslandWindow",
        "MultitaskingViewFrame",
        "ForegroundStaging",
        "TaskSwitcherWnd",
        "TaskSwitcherOverlayWnd",
        "Shell_InputSwitchTopLevelWindow",
        "Windows.UI.Core.CoreWindow",
        "LockScreenBackstopFrame",
        "SnapAssistFlyoutWindow",
    }
)

MENU_CLASS = "#32768"
UWP_FRAME_CLASS = "ApplicationFrameWindow"


@dataclass(frozen=True, slots=True)
class WindowInfo:
    """Snapshot of the attributes that decide how a top-level window is treated."""

    hwnd: int
    root: int  #: application window it belongs to, following visible owners
    pid: int
    tid: int
    cls: str
    bounds: Rect
    style: int = 0
    ex_style: int = 0

    @property
    def shell(self) -> bool:
        return self.cls in SHELL_CLASSES

    @property
    def decoration(self) -> bool:
        """Shadow and glow strips, or click-through layers, that some toolkits add around
        their windows. Lighting them would draw bright bars beside the application."""
        if not self.ex_style & api.WS_EX_LAYERED:
            return False
        thin = min(self.bounds.width, self.bounds.height) <= _DECORATION_THICKNESS
        return thin or bool(self.ex_style & api.WS_EX_TRANSPARENT)

    @property
    def transient(self) -> bool:
        """Menus, tooltips, drop-downs: popups that never appear in Alt+Tab."""
        if self.cls == MENU_CLASS:
            return True
        if self.ex_style & api.WS_EX_APPWINDOW:
            return False
        captioned = (self.style & api.WS_CAPTION) == api.WS_CAPTION
        if captioned and not self.ex_style & api.WS_EX_TOOLWINDOW:
            return False
        return bool(
            self.style & api.WS_POPUP
            or self.ex_style & (api.WS_EX_TOOLWINDOW | api.WS_EX_NOACTIVATE)
        )


#: Thinner than this, a layered window is a drop shadow or glow, not content.
_DECORATION_THICKNESS = 24


# --- single-window queries ---------------------------------------------------


def window_bounds(hwnd: int) -> Rect:
    """Visible bounds, excluding the invisible resize border and shadow."""
    r = w.RECT()
    result = api.DwmGetWindowAttribute(
        hwnd, api.DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
    )
    if result != 0 and not api.GetWindowRect(hwnd, ctypes.byref(r)):
        return Rect(0, 0, 0, 0)
    return Rect(r.left, r.top, r.right, r.bottom)


def is_cloaked(hwnd: int) -> bool:
    """Hidden by the shell, e.g. on another virtual desktop."""
    value = w.DWORD()
    result = api.DwmGetWindowAttribute(
        hwnd, api.DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)
    )
    return result == 0 and value.value != 0


def is_alive(hwnd: int) -> bool:
    return bool(api.IsWindow(hwnd))


def is_shown(hwnd: int) -> bool:
    return bool(api.IsWindowVisible(hwnd)) and not api.IsIconic(hwnd) and not is_cloaked(hwnd)


def class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    api.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def title(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    api.GetWindowTextW(hwnd, buffer, 256)
    return buffer.value


def process_and_thread(hwnd: int) -> tuple[int, int]:
    pid = w.DWORD()
    tid = api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value, tid


def is_own(hwnd: int) -> bool:
    return process_and_thread(hwnd)[0] == OWN_PID


def has_rounded_corners(hwnd: int) -> bool:
    """Windows 11 rounds floating windows, but not maximized or snapped ones."""
    if not WINDOWS_11 or api.IsZoomed(hwnd):
        return False
    return not (api.IsWindowArranged and api.IsWindowArranged(hwnd))


def resolve_app_window(hwnd: int) -> int:
    """Top-level application window for any window handle.

    Dialogs lead back to the window that owns them. The climb stops at an invisible or
    empty owner: several toolkits (Delphi, Java, WPF) parent every window to a hidden one.
    """
    current = api.GetAncestor(hwnd, api.GA_ROOT) or hwnd
    for _ in range(16):
        owner = api.GetWindow(current, api.GW_OWNER)
        if not owner or not api.IsWindowVisible(owner) or api.IsIconic(owner):
            break
        if window_bounds(owner).empty:
            break
        current = owner
    return current


def describe(hwnd: int) -> WindowInfo:
    pid, tid = process_and_thread(hwnd)
    return WindowInfo(
        hwnd=hwnd,
        root=resolve_app_window(hwnd),
        pid=pid,
        tid=tid,
        cls=class_name(hwnd),
        bounds=window_bounds(hwnd),
        style=api.GetWindowLongPtrW(hwnd, api.GWL_STYLE) & 0xFFFFFFFF,
        ex_style=api.GetWindowLongPtrW(hwnd, api.GWL_EXSTYLE) & 0xFFFFFFFF,
    )


def hosted_processes(hwnd: int) -> set[int]:
    """Process ids behind a window. UWP apps live in a child of a frame host process."""
    pids = {process_and_thread(hwnd)[0]}
    if class_name(hwnd) == UWP_FRAME_CLASS:

        @api.WNDENUMPROC
        def visit(child, _):
            pids.add(process_and_thread(child)[0])
            return True

        api.EnumChildWindows(hwnd, visit, 0)
    return pids


# --- enumeration -------------------------------------------------------------


def top_level_windows() -> list[int]:
    """Every top-level window handle, topmost first."""
    handles: list[int] = []

    @api.WNDENUMPROC
    def collect(hwnd, _):
        handles.append(hwnd)
        return True

    api.EnumWindows(collect, 0)
    return handles


def visible_windows() -> list[int]:
    """Shown, non-empty top-level windows, topmost first."""
    return [h for h in top_level_windows() if is_shown(h) and not window_bounds(h).empty]


def is_candidate(info: WindowInfo) -> bool:
    """Could a person be working in this window?"""
    return info.pid != OWN_PID and not info.shell and not info.transient


def is_opaque_application(info: WindowInfo) -> bool:
    """An ordinary application window that hides what is behind it.

    Layered windows are excluded: many are transparent overlays spanning the screen.
    """
    return is_candidate(info) and not info.ex_style & api.WS_EX_LAYERED


def foreground_window() -> int | None:
    return api.GetForegroundWindow() or None


def focusable_window(hwnd: int | None) -> WindowInfo | None:
    """Describe ``hwnd`` if it belongs to a real application, else ``None``.

    Judged by its application window, so a menu or dialog counts through its owner.
    """
    if not hwnd or not is_alive(hwnd):
        return None
    hwnd = api.GetAncestor(hwnd, api.GA_ROOT) or hwnd
    info = describe(hwnd)
    if info.pid == OWN_PID or info.shell or not is_shown(hwnd) or info.bounds.empty:
        return None
    if info.root != hwnd:
        owner = describe(info.root)
        return info if not owner.shell and owner.pid != OWN_PID else None
    return None if info.transient and not _accepts_focus(info) else info


def _accepts_focus(info: WindowInfo) -> bool:
    """A caption-less popup that activates is an app too (borderless games, launchers)."""
    return not info.ex_style & (api.WS_EX_NOACTIVATE | api.WS_EX_TOOLWINDOW)


def topmost_application(within: Rect | None = None) -> WindowInfo | None:
    """Frontmost ordinary application, optionally one lying mostly inside ``within``."""
    for hwnd in visible_windows():
        info = focusable_window(hwnd)
        if info is None or info.root != hwnd:
            continue
        if within is not None:
            x, y = info.bounds.center
            overlap = info.bounds.intersect(within).area
            if not within.contains_point(x, y) and overlap * 2 < info.bounds.area:
                continue
        return info
    return None


# --- grouping ----------------------------------------------------------------


def is_related(target: WindowInfo, other: WindowInfo, target_pids: Iterable[int] = ()) -> bool:
    """Does ``other`` visually belong to the focused application ``target``?

    * Anything that resolves to the same application window: dialogs, tool palettes.
    * Menus and popups from the same process that have no usable owner.

    Explorer hosts the taskbar and desktop alongside its folder windows in one process, so
    for processes with shell surfaces the popup must come from the same UI thread.
    """
    if other.hwnd == target.hwnd:
        return True
    if other.decoration:
        return False
    if other.root == target.root:
        return True
    if other.shell or not other.transient:
        return False
    if other.root != other.hwnd:
        return False  # owned by a different application window
    if target.cls in ("CabinetWClass", "ExploreWClass"):
        return other.tid == target.tid
    return other.pid == target.pid or other.pid in set(target_pids)


def activate(hwnd: int) -> bool:
    return bool(api.SetForegroundWindow(hwnd))
