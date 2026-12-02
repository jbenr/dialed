"""Native overlay windows.

Overlays are plain Win32 windows rather than Qt ones. They live entirely in physical
pixels, so mixed-DPI desktops need no rounding, and their native styles are exactly the
ones set here. All methods must be called on the thread that created the window.
"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Sequence

from deep_focus import APP_ID
from deep_focus.core.planner import Opening
from deep_focus.geometry import Rect
from deep_focus.platform.windows import api

log = logging.getLogger(__name__)

OVERLAY_CLASS = f"{APP_ID}Overlay"

_registered = False


@api.WNDPROC
def _overlay_proc(hwnd, message, wparam, lparam):
    if message == api.WM_MOUSEACTIVATE:
        return api.MA_NOACTIVATEANDEAT  # a click may be swallowed, never take focus
    if message == api.WM_CLOSE:
        return 0  # only the overlay manager closes overlays
    return api.DefWindowProcW(hwnd, message, wparam, lparam)


def _ensure_class() -> None:
    global _registered
    if _registered:
        return
    definition = api.WNDCLASSEXW(
        cbSize=ctypes.sizeof(api.WNDCLASSEXW),
        style=api.CS_OWNDC,
        lpfnWndProc=_overlay_proc,
        hInstance=api.GetModuleHandleW(None),
        hCursor=api.LoadCursorW(None, api.IDC_ARROW),
        hbrBackground=api.GetStockObject(api.BLACK_BRUSH),
        lpszClassName=OVERLAY_CLASS,
    )
    if not api.RegisterClassExW(ctypes.byref(definition)):
        raise api.winerror("RegisterClassEx")
    _registered = True


class NativeWindow:
    """A borderless, never-activating, topmost black window with constant opacity."""

    def __init__(self, bounds: Rect, *, click_through: bool, name: str = "overlay"):
        _ensure_class()
        self.bounds = bounds
        self._alpha = 0
        self._visible = False
        self._click_through = click_through
        self._openings: tuple[Opening, ...] = ()
        ex_style = (
            api.WS_EX_TOPMOST | api.WS_EX_TOOLWINDOW | api.WS_EX_NOACTIVATE | api.WS_EX_LAYERED
        )
        if click_through:
            ex_style |= api.WS_EX_TRANSPARENT
        self.hwnd = api.CreateWindowExW(
            ex_style, OVERLAY_CLASS, f"{APP_ID} {name}", api.WS_POPUP,
            bounds.left, bounds.top, bounds.width, bounds.height,
            None, None, api.GetModuleHandleW(None), None,
        )  # fmt: skip
        if not self.hwnd:
            raise api.winerror("CreateWindowEx")
        # Documented opt-out from the shell's fullscreen-app heuristic, which would
        # otherwise push the taskbar down and silence notifications.
        api.SetPropW(self.hwnd, "NonRudeHWND", 1)
        if not api.SetLayeredWindowAttributes(self.hwnd, 0, 0, api.LWA_ALPHA):
            error = api.winerror("SetLayeredWindowAttributes")
            self.destroy()
            raise error

    @property
    def alive(self) -> bool:
        return bool(self.hwnd) and bool(api.IsWindow(self.hwnd))

    @property
    def visible(self) -> bool:
        return self._visible

    @property
    def opacity(self) -> float:
        return self._alpha / 255

    def set_opacity(self, opacity: float, below: NativeWindow | None = None) -> None:
        """Set opacity, showing the window when it becomes visible and hiding it at zero.

        When it has to be shown it goes directly under ``below`` if that window is on
        screen, and otherwise to the top.
        """
        alpha = max(0, min(255, round(opacity * 255)))
        if alpha != self._alpha:
            self._alpha = alpha
            if not api.SetLayeredWindowAttributes(self.hwnd, 0, alpha, api.LWA_ALPHA):
                raise api.winerror("SetLayeredWindowAttributes")
        if alpha and not self._visible:
            self._show(below)
        elif not alpha and self._visible:
            self.hide()

    def _show(self, below: NativeWindow | None) -> None:
        self._visible = True
        after = below.hwnd if below and below.visible else api.HWND_TOPMOST
        flags = api.SWP_NOMOVE | api.SWP_NOSIZE | api.SWP_NOACTIVATE | api.SWP_SHOWWINDOW
        api.SetWindowPos(self.hwnd, after, 0, 0, 0, 0, flags | api.SWP_NOOWNERZORDER)

    def hide(self) -> None:
        self._visible = False
        if self.hwnd:
            api.ShowWindow(self.hwnd, api.SW_HIDE)

    def set_click_through(self, enabled: bool) -> None:
        if enabled == self._click_through:
            return
        self._click_through = enabled
        style = api.GetWindowLongPtrW(self.hwnd, api.GWL_EXSTYLE)
        style = style | api.WS_EX_TRANSPARENT if enabled else style & ~api.WS_EX_TRANSPARENT
        api.SetWindowLongPtrW(self.hwnd, api.GWL_EXSTYLE, style)

    def set_openings(self, openings: Sequence[Opening]) -> None:
        """Cut holes through the window, in order. Drawing and hit-testing are both clipped."""
        openings = tuple(openings)
        if openings == self._openings:
            return
        self._openings = openings
        if not openings:
            api.SetWindowRgn(self.hwnd, None, True)
            return
        region = api.CreateRectRgn(0, 0, self.bounds.width, self.bounds.height)
        for opening in openings:
            r = opening.rect
            if opening.radius > 0:
                diameter = opening.radius * 2
                # CreateRoundRectRgn excludes one extra pixel on the right and bottom.
                hole = api.CreateRoundRectRgn(
                    r.left, r.top, r.right + 1, r.bottom + 1, diameter, diameter
                )
            else:
                hole = api.CreateRectRgn(r.left, r.top, r.right, r.bottom)
            mode = api.RGN_DIFF if opening.lit else api.RGN_OR
            api.CombineRgn(region, region, hole, mode)
            api.DeleteObject(hole)
        if not api.SetWindowRgn(self.hwnd, region, True):  # takes ownership on success
            api.DeleteObject(region)

    def raise_to_top(self) -> None:
        flags = api.SWP_NOMOVE | api.SWP_NOSIZE | api.SWP_NOACTIVATE | api.SWP_NOOWNERZORDER
        api.SetWindowPos(self.hwnd, api.HWND_TOPMOST, 0, 0, 0, 0, flags)

    def destroy(self) -> None:
        hwnd, self.hwnd = self.hwnd, None
        self._visible = False
        if hwnd and api.IsWindow(hwnd):
            api.RemovePropW(hwnd, "NonRudeHWND")
            api.DestroyWindow(hwnd)


def create_child_surface(parent: int, width: int, height: int) -> int:
    """A bare child window for rendering inside a Qt widget (the settings preview)."""
    _ensure_class()
    hwnd = api.CreateWindowExW(
        0, OVERLAY_CLASS, None, api.WS_CHILD | api.WS_VISIBLE,
        0, 0, max(1, width), max(1, height),
        parent, None, api.GetModuleHandleW(None), None,
    )  # fmt: skip
    if not hwnd:
        raise api.winerror("CreateWindowEx (preview)")
    return hwnd
