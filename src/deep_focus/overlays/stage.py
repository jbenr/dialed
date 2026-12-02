"""Everything Deep Focus draws on one monitor.

A stage stacks, from bottom to top:

* two black *dim layers* with openings for the focused application. Normally only one is
  visible; when the spotlight moves between windows they cross-fade;
* an *ambient window* hosting the animation.

Because the ambient window sits above the dim layers, a monitor can change role in either
direction without the desktop ever being exposed: the layer being revealed is already in
place before the one covering it starts to fade.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from deep_focus.core.planner import Opening, Role
from deep_focus.core.transitions import Animated, split_dim
from deep_focus.geometry import Monitor, Rect
from deep_focus.platform.windows.native_window import NativeWindow


class Renderer(Protocol):
    """The part of the rendering engine a stage relies on."""

    def add_target(self, key: str, hwnd: int, bounds: Rect, virtual: Rect) -> None: ...
    def remove_target(self, key: str) -> None: ...
    def set_visible(self, key: str, visible: bool) -> None: ...


class MonitorStage:
    def __init__(self, monitor: Monitor, virtual: Rect, renderer: Renderer | None):
        self.monitor = monitor
        self.role = Role.CLEAR
        self._virtual = virtual
        self._renderer = renderer
        self._protected = True
        self._front: NativeWindow | None = None
        self._back: NativeWindow | None = None
        self._ambient_window: NativeWindow | None = None
        self._rendering = False
        self._dim = Animated(0.0)
        self._share = Animated(1.0)  #: share of the dim carried by the front layer
        self._ambient = Animated(0.0)

    # -- inputs ---------------------------------------------------------------

    def set_role(
        self, role: Role, dim_level: float, now: float, duration: float, *, protected: bool
    ) -> None:
        self.role = role
        self._protected = protected
        if role is Role.AMBIENT:
            # The dim, if any, stays where it is until the ambient window covers it.
            self._ensure_ambient()
            self._ambient.animate_to(1.0, now, duration)
        else:
            if self._covered(now):
                self._dim.set(dim_level)  # hidden behind the ambient window
            else:
                self._dim.animate_to(dim_level, now, duration)
            self._ambient.animate_to(0.0, now, duration)
        if self._ambient_window:
            self._ambient_window.set_click_through(not (role is Role.AMBIENT and protected))

    def set_openings(
        self, openings: Sequence[Opening], now: float, crossfade: float = 0.0
    ) -> None:
        """Move the spotlight. ``crossfade`` (seconds) blends from the previous one."""
        if crossfade > 0 and self._dim.value(now) > 0 and not self._covered(now):
            share = self._share.value(now)
            self._front, self._back = self._back, self._front
            # The incoming front layer inherits the opacity it already had as the back
            # layer, so interrupting a cross-fade does not jump.
            self._share.set(1.0 - share)
            self._share.animate_to(1.0, now, crossfade)
        self._ensure_front().set_openings(openings)

    # -- output ---------------------------------------------------------------

    def tick(self, now: float) -> bool:
        """Apply animated values. Returns whether anything is still moving."""
        covered = self._covered(now)
        if covered:
            self._dim.set(0.0)
            self._share.set(1.0)
        dim, ambient = self._dim.value(now), self._ambient.value(now)

        if self._ambient_window:
            self._ambient_window.set_opacity(ambient)
            self._set_rendering(ambient > 0)

        front, back = split_dim(dim, self._share.value(now))
        if front or self._front:
            self._ensure_front().set_opacity(front, below=self._ambient_window)
        if back and not self._back:
            self._back = self._new_dim_layer()
        if self._back:
            self._back.set_opacity(back, below=self._ambient_window)
        return any(a.running(now) for a in (self._dim, self._share, self._ambient))

    def raise_to_top(self) -> None:
        for window in (self._back, self._front, self._ambient_window):
            if window and window.visible:
                window.raise_to_top()

    def hide_now(self) -> None:
        """Remove everything from the screen immediately, without any transition."""
        for animated in (self._dim, self._ambient):
            animated.set(0.0)
        for window in self._windows():
            window.hide()
        self._set_rendering(False)

    def rebuild_ambient(self) -> None:
        """Replace the ambient window with a fresh, plain black one."""
        if not self._ambient_window:
            return
        old, self._ambient_window = self._ambient_window, None
        self._release_renderer()
        self._renderer = None
        self._ensure_ambient()
        self._ambient_window.set_opacity(old.opacity)
        old.destroy()

    def destroy(self) -> None:
        self._release_renderer()
        for window in self._windows():
            window.destroy()
        self._front = self._back = self._ambient_window = None

    # -- queries --------------------------------------------------------------

    @property
    def healthy(self) -> bool:
        return all(window.alive for window in self._windows())

    @property
    def dim_handles(self) -> list[int]:
        return [w.hwnd for w in (self._front, self._back) if w and w.visible]

    @property
    def visible_handles(self) -> list[int]:
        return [w.hwnd for w in self._windows() if w.visible]

    # -- internals ------------------------------------------------------------

    def _covered(self, now: float) -> bool:
        return self._ambient_window is not None and self._ambient.value(now) >= 1.0

    def _windows(self) -> list[NativeWindow]:
        return [w for w in (self._front, self._back, self._ambient_window) if w]

    def _new_dim_layer(self) -> NativeWindow:
        return NativeWindow(self.monitor.bounds, click_through=True, name="dim")

    def _ensure_front(self) -> NativeWindow:
        if self._front is None:
            self._front = self._new_dim_layer()
        return self._front

    def _ensure_ambient(self) -> None:
        if self._ambient_window is not None:
            return
        self._ambient_window = NativeWindow(
            self.monitor.bounds, click_through=not self._protected, name="ambient"
        )
        if self._renderer:
            self._renderer.add_target(
                self.monitor.id, self._ambient_window.hwnd, self.monitor.bounds, self._virtual
            )

    def _set_rendering(self, enabled: bool) -> None:
        if enabled != self._rendering and self._renderer:
            self._rendering = enabled
            self._renderer.set_visible(self.monitor.id, enabled)

    def _release_renderer(self) -> None:
        if self._renderer and self._ambient_window:
            self._renderer.remove_target(self.monitor.id)
        self._rendering = False
