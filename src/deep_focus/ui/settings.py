"""The settings window. Changes apply immediately and are saved automatically."""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from ctypes import wintypes as w
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from deep_focus import APP_NAME, __version__
from deep_focus.config.models import (
    FPS_CHOICES,
    AnimationConfig,
    FocusConfig,
    HotkeyConfig,
    MonitorOverride,
    PerformanceConfig,
    bounds,
)
from deep_focus.core.planner import Environment, InputPolicy, Tracking
from deep_focus.core.state import FocusState
from deep_focus.geometry import Monitor
from deep_focus.platform.windows import api
from deep_focus.platform.windows.monitors import enumerate_monitors
from deep_focus.rendering.palettes import PALETTES
from deep_focus.ui import labels, theme
from deep_focus.ui.icons import app_icon
from deep_focus.ui.monitor_layout import MonitorLayout
from deep_focus.ui.preview import AnimationPreview
from deep_focus.ui.widgets import (
    ChoiceRow,
    ConfirmButton,
    HotkeyButton,
    Row,
    SliderRow,
    SwitchRow,
    milliseconds,
    multiplier,
    percent,
)

if TYPE_CHECKING:
    from deep_focus.app import DeepFocusApp

_STATUS = {
    FocusState.DISABLED: "Focus mode is off",
    FocusState.ENTERING: "Entering focus…",
    FocusState.ACTIVE: "Focus mode is on",
    FocusState.EXITING: "Leaving focus…",
    FocusState.ERROR: "Focus mode stopped",
}


class SettingsWindow(QWidget):
    closed = Signal()

    def __init__(self, app: DeepFocusApp):
        super().__init__(None, Qt.WindowType.Window)
        self._app = app
        self._syncers: list[Callable[[], None]] = []
        self._monitors: list[Monitor] = []
        self._selected_monitor: str | None = None
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(f"{APP_NAME} Settings")
        self.setWindowIcon(app_icon(True))
        self.setStyleSheet(theme.settings_style())
        self.resize(820, 640)
        self.setMinimumSize(700, 520)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        self._nav = QButtonGroup(self)
        self._nav.setExclusive(True)
        root.addWidget(self._build_sidebar())
        root.addWidget(self._stack, 1)
        for title, build in (
            ("General", self._build_general),
            ("Focus", self._build_focus),
            ("Appearance", self._build_appearance),
            ("Performance", self._build_performance),
            ("Monitors", self._build_monitors),
            ("Shortcuts", self._build_shortcuts),
        ):
            self._add_page(title, build)
        self._nav.buttons()[0].setChecked(True)
        self._nav.buttons()[0].setFocus()

        app.focus.active_monitor_changed.connect(self._sync_monitors)
        app.system.displays_changed.connect(self._reload_monitors)
        self._reload_monitors()
        self.set_focus_state(app.focus.state)
        self.sync()

    # -- window -----------------------------------------------------------------

    def present(self) -> None:
        """Show on the monitor in use: the active one, or the one with the pointer."""
        if not self.isVisible():
            self._place()
            self._darken_title_bar()
            self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def _place(self) -> None:
        active = next(
            (m for m in self._monitors if m.id == self._app.focus.active_monitor_id), None
        )
        if active is not None:
            center = QPoint(*(round(v) for v in active.point_to_logical(*active.work_area.center)))
            screen = QGuiApplication.screenAt(center)
        else:
            screen = QGuiApplication.screenAt(QCursor.pos())
        screen = screen or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.setScreen(screen)
        self.resize(min(820, area.width() - 40), min(640, area.height() - 60))
        self.move(area.center() - QPoint(self.width() // 2, self.height() // 2))

    def _darken_title_bar(self) -> None:
        hwnd = int(self.winId())
        enabled = w.BOOL(True)
        api.DwmSetWindowAttribute(
            hwnd, api.DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(enabled), ctypes.sizeof(enabled)
        )
        r, g, b = (int(theme.BACKGROUND[i : i + 2], 16) for i in (1, 3, 5))
        color = w.DWORD(r | g << 8 | b << 16)  # Windows 11; ignored on older versions
        api.DwmSetWindowAttribute(
            hwnd, api.DWMWA_CAPTION_COLOR, ctypes.byref(color), ctypes.sizeof(color)
        )

    def closeEvent(self, event) -> None:
        self._preview.release()
        super().closeEvent(event)
        self.closed.emit()

    def set_focus_state(self, state: FocusState) -> None:
        self._status.setText(_STATUS[state])
        self._sync_monitors()

    def sync(self) -> None:
        """Show the current configuration in every control."""
        for synchronise in self._syncers:
            synchronise()

    # -- scaffolding --------------------------------------------------------------

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        sidebar.setFixedWidth(196)
        self._side = QVBoxLayout(sidebar)
        self._side.setContentsMargins(16, 24, 16, 18)
        self._side.setSpacing(3)
        mark = QLabel()
        mark.setPixmap(app_icon(True).pixmap(30, 30))
        wordmark = QLabel(APP_NAME)
        wordmark.setObjectName("wordmark")
        header = QHBoxLayout()
        header.setContentsMargins(8, 0, 0, 20)
        header.setSpacing(10)
        header.addWidget(mark)
        header.addWidget(wordmark, 1)
        self._side.addLayout(header)
        self._side.addStretch(1)
        self._status = QLabel()
        self._status.setObjectName("status")
        version = QLabel(f"Version {__version__}")
        version.setObjectName("status")
        reset = self._reset = ConfirmButton("Reset to Defaults", "Click again to reset")
        reset.setObjectName("action")
        reset.confirmed.connect(self._app.reset_to_defaults)
        for label in (self._status, version):
            label.setContentsMargins(8, 0, 0, 2)
            self._side.addWidget(label)
        self._side.addSpacing(10)
        self._side.addWidget(reset)
        return sidebar

    def _add_page(self, title: str, build: Callable[[QVBoxLayout], None]) -> None:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(34, 28, 12, 12)
        outer.setSpacing(0)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        outer.addWidget(heading)
        outer.addSpacing(14)
        self._fixed = outer  # widgets placed above the scrolling part
        content = QWidget()
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 22, 12)
        rows.setSpacing(2)
        build(rows)
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll, 1)
        index = self._stack.addWidget(page)

        button = QPushButton(title)
        button.setObjectName("nav")
        button.setCheckable(True)
        button.clicked.connect(lambda: self._stack.setCurrentIndex(index))
        self._nav.addButton(button)
        self._side.insertWidget(1 + index, button)

    def _bind(self, row, section: str, name: str) -> Row:
        """Connect a row to one configuration field, in both directions."""

        def show() -> None:
            row.set_value(getattr(getattr(self._app.config, section), name))

        def store(value) -> None:
            self._app.change(lambda c: setattr(getattr(c, section), name, value))

        row.changed.connect(store)
        self._syncers.append(show)
        return row

    def _bind_choice_hint(self, row: ChoiceRow, section: str, name: str, hints: dict) -> None:
        self._syncers.append(
            lambda: row.set_hint(hints[getattr(getattr(self._app.config, section), name)])
        )

    def _slider(self, section: type, name: str, title: str, step: float, text, hint: str = ""):
        low, high = bounds(section, name)
        return SliderRow(title, low, high, step, text, hint)

    # -- pages ----------------------------------------------------------------------

    def _build_general(self, rows: QVBoxLayout) -> None:
        rows.addWidget(
            self._bind(SwitchRow("Launch at Windows startup"), "general", "launch_at_startup")
        )
        rows.addWidget(
            self._bind(
                SwitchRow("Start minimized to tray", "Otherwise this window opens on launch."),
                "general",
                "start_minimized",
            )
        )
        environment = ChoiceRow("Environment", list(labels.ENVIRONMENTS.items()))
        self._bind_choice_hint(environment, "focus", "environment", labels.ENVIRONMENT_HINTS)
        rows.addWidget(self._bind(environment, "focus", "environment"))
        self._add_tracking(rows)
        policy = ChoiceRow("Ambient monitor input", list(labels.INPUT_POLICIES.items()))
        self._bind_choice_hint(policy, "focus", "ambient_input_policy", labels.INPUT_POLICY_HINTS)
        rows.addWidget(self._bind(policy, "focus", "ambient_input_policy"))
        assert set(labels.ENVIRONMENTS) == set(Environment)
        assert set(labels.INPUT_POLICIES) == set(InputPolicy)

    def _add_tracking(self, rows: QVBoxLayout) -> None:
        tracking = ChoiceRow("Focus tracking", [(t, labels.TRACKING[t]) for t in Tracking])
        self._bind_choice_hint(tracking, "focus", "tracking", labels.TRACKING_HINTS)
        rows.addWidget(self._bind(tracking, "focus", "tracking"))

    def _build_focus(self, rows: QVBoxLayout) -> None:
        rows.addWidget(
            self._bind(
                self._slider(
                    FocusConfig, "background_opacity", "Background dimming", 0.01, percent,
                    "Around the focused application.",
                ),
                "focus",
                "background_opacity",
            )
        )  # fmt: skip
        rows.addWidget(
            self._bind(
                self._slider(
                    FocusConfig, "inactive_monitor_opacity", "Inactive monitor dimming", 0.01,
                    percent, "Used by Soft Focus.",
                ),
                "focus",
                "inactive_monitor_opacity",
            )
        )  # fmt: skip
        rows.addWidget(
            self._bind(
                _IntSlider(
                    self._slider(FocusConfig, "transition_ms", "Transition duration", 50,
                                 milliseconds)
                ),
                "focus",
                "transition_ms",
            )
        )  # fmt: skip
        self._add_tracking(rows)

    def _build_appearance(self, rows: QVBoxLayout) -> None:
        self._preview = AnimationPreview(self._app.engine)
        self._fixed.addWidget(self._preview)
        self._fixed.addSpacing(10)
        animations = [(a.id, a.name) for a in self._app.registry.animations]
        rows.addWidget(self._bind(ChoiceRow("Animation", animations), "animation", "name"))
        for name, title, step, text, hint in (
            ("speed", "Speed", 0.05, multiplier, ""),
            ("brightness", "Brightness", 0.01, percent, ""),
            ("intensity", "Intensity", 0.01, percent, "How present clouds, light and motion are."),
        ):
            rows.addWidget(
                self._bind(
                    self._slider(AnimationConfig, name, title, step, text, hint), "animation", name
                )
            )
        palettes = [(p.id, p.name) for p in PALETTES.values()]
        rows.addWidget(self._bind(ChoiceRow("Color palette", palettes), "animation", "palette"))
        rows.addWidget(
            self._bind(
                ChoiceRow(
                    "Across monitors",
                    [(True, "Continuous"), (False, "Independent")],
                    "One scene spanning all monitors, or a different view on each.",
                ),
                "animation",
                "continuous",
            )
        )

    def _build_performance(self, rows: QVBoxLayout) -> None:
        fps = [(f, f"{f} FPS") for f in FPS_CHOICES]
        rows.addWidget(self._bind(ChoiceRow("Frame rate", fps), "performance", "target_fps"))
        rows.addWidget(
            self._bind(
                self._slider(
                    PerformanceConfig, "resolution_scale", "Render resolution", 0.05, percent,
                    "Lower values use less GPU and look slightly softer.",
                ),
                "performance",
                "resolution_scale",
            )
        )  # fmt: skip
        for name, title, hint in (
            (
                "adaptive_quality",
                "Automatic quality reduction",
                "Lowers the resolution while the graphics card is busy with other work.",
            ),
            ("battery_saver", "Battery saving", "On battery: at most 15 FPS, lower resolution."),
            ("pause_on_lock", "Pause while Windows is locked", ""),
        ):
            rows.addWidget(self._bind(SwitchRow(title, hint), "performance", name))

    def _build_monitors(self, rows: QVBoxLayout) -> None:
        self._layout_view = MonitorLayout()
        self._layout_view.selected.connect(self._select_monitor)
        rows.addWidget(self._layout_view)
        rows.addSpacing(8)
        self._monitor_title = QLabel()
        self._monitor_details = QLabel()
        self._monitor_details.setObjectName("hint")
        rows.addWidget(self._monitor_title)
        rows.addWidget(self._monitor_details)
        rows.addSpacing(6)

        self._activate_button = QPushButton("Make active")
        self._activate_button.setObjectName("action")
        self._activate_button.clicked.connect(self._activate_monitor)
        self._activate_row = Row("Active monitor", " ", self._activate_button)
        rows.addWidget(self._activate_row)
        self._exclude = SwitchRow("Exclude from focus mode", "This monitor is never covered.")
        self._exclude.changed.connect(self._set_excluded)
        rows.addWidget(self._exclude)
        animations = [(None, "Same as others")]
        animations += [(a.id, a.name) for a in self._app.registry.animations]
        self._override_animation = ChoiceRow("Animation", animations)
        self._override_animation.changed.connect(lambda v: self._set_override("animation", v))
        rows.addWidget(self._override_animation)
        self._override_enabled = SwitchRow("Own brightness")
        self._override_enabled.changed.connect(
            lambda on: self._set_override(
                "brightness", self._app.config.animation.brightness if on else None
            )
        )
        rows.addWidget(self._override_enabled)
        self._override_brightness = self._slider(
            AnimationConfig, "brightness", "Brightness", 0.01, percent
        )
        self._override_brightness.changed.connect(lambda v: self._set_override("brightness", v))
        rows.addWidget(self._override_brightness)
        self._syncers.append(self._sync_monitors)

    def _build_shortcuts(self, rows: QVBoxLayout) -> None:
        note = QLabel("Click a shortcut, then press the new combination. Esc cancels.")
        note.setObjectName("hint")
        rows.addWidget(note)
        rows.addSpacing(6)
        self._hotkey_rows: dict[str, tuple[Row, HotkeyButton]] = {}
        for name, title in labels.HOTKEYS.items():
            button = HotkeyButton()
            button.recording.connect(self._on_recording)
            button.recorded.connect(lambda text, n=name: self._store_hotkey(n, text))
            row = Row(title, "", button)
            row.hint.setObjectName("warning")
            rows.addWidget(row)
            self._hotkey_rows[name] = (row, button)
        restore = QPushButton("Restore default shortcuts")
        restore.setObjectName("action")
        restore.clicked.connect(
            lambda: self._app.change(lambda c: setattr(c, "hotkeys", HotkeyConfig()))
        )
        rows.addSpacing(10)
        rows.addWidget(restore, 0, Qt.AlignmentFlag.AlignLeft)
        self._syncers.append(self._sync_hotkeys)

    # -- shortcuts --------------------------------------------------------------------

    def _on_recording(self, recording: bool) -> None:
        if recording:
            self._app.suspend_hotkeys()  # otherwise the current ones would fire
        else:
            self._app.apply_hotkeys()
            self._sync_hotkeys()

    def _store_hotkey(self, name: str, text: str) -> None:
        self._app.change(lambda c: setattr(c.hotkeys, name, text))

    def _sync_hotkeys(self) -> None:
        errors = self._app.hotkeys.errors
        for name, (row, button) in self._hotkey_rows.items():
            button.set_hotkey(getattr(self._app.config.hotkeys, name))
            row.set_hint(f"Unavailable: {errors[name]}" if name in errors else "")

    # -- monitors -----------------------------------------------------------------------

    def _reload_monitors(self) -> None:
        self._monitors = enumerate_monitors()
        if self._monitor() is None and self._monitors:
            primary = next((m for m in self._monitors if m.primary), self._monitors[0])
            self._selected_monitor = primary.id
        self._sync_monitors()

    def _monitor(self) -> Monitor | None:
        return next((m for m in self._monitors if m.id == self._selected_monitor), None)

    def _select_monitor(self, monitor_id: str) -> None:
        self._selected_monitor = monitor_id
        self._sync_monitors()

    def _sync_monitors(self) -> None:
        monitor = self._monitor()
        if monitor is None:
            return
        app, config = self._app, self._app.config.monitors
        excluded = monitor.id in config.excluded
        active = app.focus.active_monitor_id
        self._layout_view.update_state(
            self._monitors, app.focus.roles(), active, config.excluded, monitor.id
        )
        kind = "Primary monitor" if monitor.primary else "Monitor"
        turned = ", portrait" if monitor.portrait else ""
        self._monitor_title.setText(monitor.name)
        self._monitor_details.setText(
            f"{kind}{turned}  ·  {monitor.bounds.width} × {monitor.bounds.height}"
            f"  ·  {monitor.scale * 100:.0f}% scaling"
            f"  ·  at {monitor.bounds.left}, {monitor.bounds.top}"
        )
        engaged = app.focus.engaged
        self._activate_button.setEnabled(engaged and not excluded and monitor.id != active)
        self._activate_row.set_hint(
            "This is the active monitor."
            if monitor.id == active
            else "Move the spotlight to this monitor."
            if engaged
            else "Available while focus mode is on."
        )
        override = config.overrides.get(monitor.id, MonitorOverride())
        self._exclude.set_value(excluded)
        self._override_animation.set_value(override.animation)
        self._override_enabled.set_value(override.brightness is not None)
        self._override_brightness.setVisible(override.brightness is not None)
        self._override_brightness.set_value(
            app.config.animation.brightness if override.brightness is None else override.brightness
        )
        for row in (self._override_animation, self._override_enabled, self._override_brightness):
            row.setEnabled(not excluded)

    def _activate_monitor(self) -> None:
        if self._selected_monitor:
            self._app.focus.select_monitor(self._selected_monitor, focus=False)

    def _set_excluded(self, excluded: bool) -> None:
        monitor_id = self._selected_monitor

        def mutate(config) -> None:
            entries = [m for m in config.monitors.excluded if m != monitor_id]
            config.monitors.excluded = [*entries, monitor_id] if excluded else entries

        self._app.change(mutate)

    def _set_override(self, name: str, value) -> None:
        monitor_id = self._selected_monitor

        def mutate(config) -> None:
            overrides = config.monitors.overrides
            entry = overrides.get(monitor_id, MonitorOverride())
            setattr(entry, name, value)
            if entry == MonitorOverride():
                overrides.pop(monitor_id, None)
            else:
                overrides[monitor_id] = entry

        self._app.change(mutate)


class _IntSlider(QWidget):
    """Adapts a slider row to an integer setting."""

    changed = Signal(int)

    def __init__(self, row: SliderRow):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(row)
        self._row = row
        row.changed.connect(lambda v: self.changed.emit(round(v)))

    def set_value(self, value: int) -> None:
        self._row.set_value(value)
