"""Live animation preview, drawn by the same engine as the overlays."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from deep_focus.geometry import Rect
from deep_focus.platform.windows import api
from deep_focus.platform.windows.native_window import create_child_surface
from deep_focus.rendering.engine import RenderEngine

_KEY = "settings-preview"
#: The preview shows this much of the scene; small enough that stars remain visible.
_SCENE = Rect(0, 0, 1060, 480)


class AnimationPreview(QWidget):
    """Hosts a native child window that the render thread draws into."""

    def __init__(self, engine: RenderEngine, parent: QWidget | None = None):
        super().__init__(parent)
        self._engine = engine
        self._surface: int | None = None
        # Only this widget needs a native window, not every widget around it.
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setFixedHeight(204)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._surface is None:
            width, height = self._pixels()
            self._surface = create_child_surface(int(self.winId()), width, height)
            self._round_corners(width, height)
            self._engine.add_target(_KEY, self._surface, _SCENE, _SCENE, preview=True)
        self._engine.set_visible(_KEY, True)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if self._surface is not None:
            self._engine.set_visible(_KEY, False)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._surface is not None:
            width, height = self._pixels()
            flags = api.SWP_NOZORDER | api.SWP_NOACTIVATE
            api.SetWindowPos(self._surface, None, 0, 0, width, height, flags)
            self._round_corners(width, height)

    def release(self) -> None:
        """Detach from the render thread before the window goes away."""
        if self._surface is not None:
            self._engine.remove_target(_KEY)
            api.DestroyWindow(self._surface)
            self._surface = None

    def _pixels(self) -> tuple[int, int]:
        ratio = self.devicePixelRatioF()
        return max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio))

    def _round_corners(self, width: int, height: int) -> None:
        diameter = round(18 * self.devicePixelRatioF())
        region = api.CreateRoundRectRgn(0, 0, width + 1, height + 1, diameter, diameter)
        if not api.SetWindowRgn(self._surface, region, True):
            api.DeleteObject(region)
