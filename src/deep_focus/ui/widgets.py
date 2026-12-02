"""Small custom controls used by the settings window."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from deep_focus.core import hotkey_text
from deep_focus.ui import theme


class Switch(QAbstractButton):
    """An on/off switch."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        return QSize(38, 22)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, (self.height() - 20) / 2, 36, 20)
        on = self.isChecked()
        painter.setPen(QPen(QColor(theme.ACCENT if self.hasFocus() else theme.LINE), 1))
        painter.setBrush(QColor(theme.ACCENT_DIM if on else theme.SURFACE_RAISED))
        painter.drawRoundedRect(track, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.TEXT if on else theme.TEXT_FAINT))
        painter.drawEllipse(QPointF(track.right() - 10 if on else track.left() + 10,
                                    track.center().y()), 6, 6)  # fmt: skip


def _round_pen(color: str) -> QPen:
    style, cap = Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
    return QPen(QColor(color), 3, style, cap)


class Slider(QSlider):
    """A thin slider that ignores the wheel until it has focus."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumWidth(150)
        self.setFixedHeight(22)

    def wheelEvent(self, event) -> None:
        super().wheelEvent(event) if self.hasFocus() else event.ignore()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self._follow(event.position().x())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self.isSliderDown():
            self._follow(event.position().x())

    def mouseReleaseEvent(self, _event) -> None:
        self.setSliderDown(False)

    def _follow(self, x: float) -> None:
        fraction = min(1.0, max(0.0, (x - 7) / max(1, self.width() - 14)))
        self.setValue(round(self.minimum() + fraction * (self.maximum() - self.minimum())))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = self.height() / 2
        left, right = 7.0, self.width() - 7.0
        span = max(1, self.maximum() - self.minimum())
        x = left + (right - left) * (self.value() - self.minimum()) / span
        painter.setPen(_round_pen(theme.LINE))
        painter.drawLine(QPointF(left, y), QPointF(right, y))
        painter.setPen(_round_pen(theme.ACCENT_DIM))
        painter.drawLine(QPointF(left, y), QPointF(x, y))
        painter.setPen(Qt.PenStyle.NoPen)
        if self.hasFocus():
            halo = QColor(theme.ACCENT)
            halo.setAlpha(50)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(x, y), 9, 9)
        painter.setBrush(QColor(theme.ACCENT if self.isEnabled() else theme.TEXT_FAINT))
        painter.drawEllipse(QPointF(x, y), 5.5, 5.5)


class ComboBox(QComboBox):
    """A combo box with a quiet chevron."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:
        super().wheelEvent(event) if self.hasFocus() else event.ignore()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme.TEXT_SOFT), 1.4))
        x, y = self.width() - 16, self.height() / 2
        path = QPainterPath(QPointF(x - 4, y - 2))
        path.lineTo(x, y + 2)
        path.lineTo(x + 4, y - 2)
        painter.drawPath(path)


class ConfirmButton(QPushButton):
    """Needs a second click within a few seconds."""

    confirmed = Signal()

    def __init__(self, text: str, question: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self._idle, self._question = text, question
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(lambda: self.setText(self._idle))
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
            self.setText(self._idle)
            self.confirmed.emit()
        else:
            self.setText(self._question)
            self._timer.start()


class HotkeyButton(QPushButton):
    """Shows a shortcut; click it and press the new combination."""

    recording = Signal(bool)
    recorded = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("hotkey")
        self.setCheckable(True)
        self._text = ""
        self.toggled.connect(self._on_toggled)

    def set_hotkey(self, text: str) -> None:
        self._text = text
        if not self.isChecked():
            self.setText(text.replace("+", " + "))

    def _on_toggled(self, on: bool) -> None:
        self.setText("Press a shortcut…" if on else self._text.replace("+", " + "))
        self.recording.emit(on)

    def focusOutEvent(self, event) -> None:
        self.setChecked(False)
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self.isChecked():
            super().keyPressEvent(event)
            return
        event.accept()
        flags, parts = event.modifiers(), []
        for flag, name in (
            (Qt.KeyboardModifier.ControlModifier, "Ctrl"),
            (Qt.KeyboardModifier.AltModifier, "Alt"),
            (Qt.KeyboardModifier.ShiftModifier, "Shift"),
            (Qt.KeyboardModifier.MetaModifier, "Win"),
        ):
            if flags & flag:
                parts.append(name)
        if event.key() == Qt.Key.Key_Escape and not parts:
            self.setChecked(False)
            return
        key = hotkey_text.key_name(event.nativeVirtualKey())
        if key is None:
            return  # a modifier on its own: keep waiting
        try:
            hotkey = hotkey_text.parse("+".join([*parts, key]))
        except hotkey_text.HotkeyError as exc:
            self.setText(str(exc).capitalize())
            return
        self._text = str(hotkey)
        self.setChecked(False)
        self.recorded.emit(self._text)


# --- rows ------------------------------------------------------------------------


class Row(QWidget):
    """A label with an optional hint on the left and a control on the right."""

    def __init__(self, title: str, hint: str = "", control: QWidget | None = None):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 9, 0, 9)
        layout.setSpacing(24)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(QLabel(title))
        self.hint = QLabel(hint)
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        texts.addWidget(self.hint)
        layout.addLayout(texts, 1)
        if control is not None:
            control.setAccessibleName(title)
            layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.control = control

    def set_hint(self, text: str) -> None:
        self.hint.setText(text)
        self.hint.setVisible(bool(text))


class SwitchRow(Row):
    changed = Signal(bool)

    def __init__(self, title: str, hint: str = ""):
        self.switch = Switch()
        super().__init__(title, hint, self.switch)
        self.switch.clicked.connect(self.changed)

    def set_value(self, value: bool) -> None:
        self.switch.setChecked(value)


class ChoiceRow(Row):
    changed = Signal(object)

    def __init__(self, title: str, choices: Sequence[tuple[object, str]], hint: str = ""):
        self.combo = ComboBox()
        self._values = [value for value, _ in choices]
        for _, text in choices:
            self.combo.addItem(text)
        super().__init__(title, hint, self.combo)
        self.combo.activated.connect(lambda index: self.changed.emit(self._values[index]))

    def set_value(self, value: object) -> None:
        if value in self._values:
            self.combo.setCurrentIndex(self._values.index(value))


class SliderRow(Row):
    changed = Signal(float)

    def __init__(
        self,
        title: str,
        low: float,
        high: float,
        step: float,
        text: Callable[[float], str],
        hint: str = "",
    ):
        box = QWidget()
        inner = QHBoxLayout(box)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(12)
        self.slider = Slider()
        self.label = QLabel()
        self.label.setObjectName("value")
        self.label.setMinimumWidth(54)
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        inner.addWidget(self.slider)
        inner.addWidget(self.label)
        super().__init__(title, hint, box)
        self.slider.setAccessibleName(title)
        self._low, self._step, self._text = low, step, text
        self.slider.setRange(0, round((high - low) / step))
        self.slider.setPageStep(max(1, self.slider.maximum() // 10))
        self.slider.valueChanged.connect(self._on_changed)

    def set_value(self, value: float) -> None:
        blocked = self.slider.blockSignals(True)
        self.slider.setValue(round((value - self._low) / self._step))
        self.slider.blockSignals(blocked)
        self.slider.update()
        self.label.setText(self._text(value))

    def _on_changed(self, position: int) -> None:
        value = round(self._low + position * self._step, 4)
        self.label.setText(self._text(value))
        self.changed.emit(value)


def percent(value: float) -> str:
    return f"{value * 100:.0f}%"


def milliseconds(value: float) -> str:
    return f"{value:.0f} ms"


def multiplier(value: float) -> str:
    return f"{value:.2f}x"
