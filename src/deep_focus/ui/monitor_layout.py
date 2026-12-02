"""A miniature of the real monitor arrangement."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from deep_focus.core.planner import Role
from deep_focus.geometry import Monitor, virtual_bounds
from deep_focus.ui import labels, theme


class MonitorLayout(QWidget):
    selected = Signal(str)  #: monitor id

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Monitor layout")
        self._monitors: Sequence[Monitor] = ()
        self._roles: Mapping[str, Role] = {}
        self._excluded: frozenset[str] = frozenset()
        self._active: str | None = None
        self._selected: str | None = None
        self._hover: str | None = None

    def update_state(
        self,
        monitors: Sequence[Monitor],
        roles: Mapping[str, Role],
        active: str | None,
        excluded: Sequence[str],
        selected: str | None,
    ) -> None:
        self._monitors, self._roles, self._active = monitors, roles, active
        self._excluded, self._selected = frozenset(excluded), selected
        self.update()

    def rectangles(self) -> dict[str, QRectF]:
        """Where each monitor is drawn, true to its real position and proportions."""
        if not self._monitors:
            return {}
        desktop = virtual_bounds(self._monitors)
        margin = 12
        scale = min(
            (self.width() - 2 * margin) / max(1, desktop.width),
            (self.height() - 2 * margin) / max(1, desktop.height),
        )
        dx = (self.width() - desktop.width * scale) / 2
        dy = (self.height() - desktop.height * scale) / 2
        return {
            m.id: QRectF(
                dx + (m.bounds.left - desktop.left) * scale,
                dy + (m.bounds.top - desktop.top) * scale,
                m.bounds.width * scale,
                m.bounds.height * scale,
            ).adjusted(2, 2, -2, -2)
            for m in self._monitors
        }

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rectangles = self.rectangles()
        for monitor in self._monitors:
            self._paint_monitor(painter, monitor, rectangles[monitor.id])

    def _paint_monitor(self, painter: QPainter, monitor: Monitor, rect: QRectF) -> None:
        excluded = monitor.id in self._excluded
        role = Role.EXCLUDED if excluded else self._roles.get(monitor.id)
        fill = QColor(theme.SURFACE)
        if monitor.id == self._active and not excluded:
            fill = QColor(theme.ACCENT_DIM).darker(150)
        elif monitor.id == self._hover:
            fill = QColor(theme.SURFACE_RAISED)
        line = theme.ACCENT if monitor.id == self._selected else theme.LINE
        pen = QPen(QColor(line), 1.6 if monitor.id == self._selected else 1.2)
        if excluded:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 7, 7)

        inner = rect.adjusted(8, 8, -8, -8)
        font = QFont(self.font())
        font.setPointSizeF(9.0)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_FAINT if excluded else theme.TEXT))
        name = painter.fontMetrics().elidedText(
            monitor.name, Qt.TextElideMode.ElideRight, int(inner.width())
        )
        lines = [name, f"{monitor.bounds.width} × {monitor.bounds.height}"]
        if role is not None:
            lines.append(labels.ROLES[role])
        height = painter.fontMetrics().height() + 2
        y = inner.center().y() - height * len(lines) / 2
        for index, text in enumerate(lines):
            if index:
                font.setPointSizeF(8.0)
                painter.setFont(font)
                soft = theme.ACCENT if index == 2 and not excluded else theme.TEXT_SOFT
                painter.setPen(QColor(theme.TEXT_FAINT if excluded else soft))
            painter.drawText(
                QRectF(inner.left(), y, inner.width(), height), Qt.AlignmentFlag.AlignCenter, text
            )
            y += height
        if monitor.primary:
            font.setPointSizeF(7.0)
            painter.setFont(font)
            painter.setPen(QColor(theme.TEXT_FAINT))
            painter.drawText(
                inner, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, "PRIMARY"
            )

    def _at(self, position) -> str | None:
        for key, rect in self.rectangles().items():
            if rect.contains(position):
                return key
        return None

    def mouseMoveEvent(self, event) -> None:
        hover = self._at(event.position())
        if hover != self._hover:
            self._hover = hover
            pointing = Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor
            self.setCursor(pointing)
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover = None
        self.update()

    def mousePressEvent(self, event) -> None:
        key = self._at(event.position())
        if key:
            self.selected.emit(key)

    def keyPressEvent(self, event) -> None:
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Left: -1}.get(event.key())
        ids = [m.id for m in self._monitors]
        if step is None or not ids:
            super().keyPressEvent(event)
            return
        index = ids.index(self._selected) if self._selected in ids else 0
        self.selected.emit(ids[(index + step) % len(ids)])
