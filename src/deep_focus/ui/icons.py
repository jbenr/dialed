"""The Deep Focus mark: an eclipse, drawn at whatever size is needed."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _eclipse(size: int, active: bool, color: QColor) -> QPixmap:
    """Idle: a thin crescent. Active: the full ring of a total eclipse."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    c, r = size / 2, size * 0.40
    if active:
        glow = QRadialGradient(QPointF(c, c), size / 2)
        halo = QColor(color)
        halo.setAlpha(0)
        glow.setColorAt(0.70, halo)
        halo.setAlpha(110)
        glow.setColorAt(0.80, halo)
        halo.setAlpha(0)
        glow.setColorAt(1.0, halo)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(c, c), size / 2, size / 2)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, max(1.6, size * 0.085)))
        painter.drawEllipse(QPointF(c, c), r * 0.92, r * 0.92)
    else:
        disc, shadow = QPainterPath(), QPainterPath()
        disc.addEllipse(QPointF(c, c), r, r)
        shadow.addEllipse(
            QRectF(c - r + size * 0.17, c - r - size * 0.07, 2 * r * 0.96, 2 * r * 0.96)
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(disc.subtracted(shadow))
    painter.end()
    return pixmap


def app_icon(active: bool = False, color: QColor | None = None) -> QIcon:
    icon = QIcon()
    for size in _SIZES:
        icon.addPixmap(_eclipse(size, active, color or QColor(226, 228, 238)))
    return icon


def tray_icon(active: bool) -> QIcon:
    """Monochrome icon that contrasts with the taskbar theme."""
    return app_icon(active, QColor(240, 241, 246) if _dark_taskbar() else QColor(28, 29, 36))


def _dark_taskbar() -> bool:
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, "SystemUsesLightTheme")[0] == 0
    except OSError:
        return True
