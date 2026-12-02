"""System tray icon and menu."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from deep_focus import APP_NAME
from deep_focus.config.models import Config
from deep_focus.core.planner import Environment, Tracking
from deep_focus.ui import labels
from deep_focus.ui.icons import tray_icon
from deep_focus.ui.theme import menu_style


class Tray(QObject):
    toggle_requested = Signal()
    environment_chosen = Signal(object)
    tracking_chosen = Signal(object)
    animation_chosen = Signal(str)
    settings_requested = Signal()
    startup_toggled = Signal(bool)
    about_requested = Signal()
    quit_requested = Signal()

    def __init__(self, animations: Sequence[tuple[str, str]], parent: QObject | None = None):
        super().__init__(parent)
        self._menu = QMenu()
        self._menu.setStyleSheet(menu_style())
        self._toggle = self._menu.addAction("Enter Focus")
        # Deferred so that the menu has closed and the foreground window is a real
        # application again by the time focus mode looks for one.
        self._toggle.triggered.connect(lambda: QTimer.singleShot(150, self.toggle_requested.emit))
        self._menu.addSeparator()
        self._environment = self._submenu(
            "Focus Environment",
            [(e, labels.ENVIRONMENTS[e]) for e in Environment],
            self.environment_chosen,
        )
        self._tracking = self._submenu(
            "Focus Tracking",
            [(t, labels.TRACKING_SHORT[t]) for t in Tracking],
            self.tracking_chosen,
        )
        self._animation = self._submenu("Animation", animations, self.animation_chosen)
        self._menu.addSeparator()
        self._menu.addAction("Settings").triggered.connect(self.settings_requested)
        self._startup = self._menu.addAction("Launch at Startup")
        self._startup.setCheckable(True)
        self._startup.triggered.connect(self.startup_toggled)
        self._menu.addSeparator()
        self._menu.addAction("About").triggered.connect(self.about_requested)
        self._menu.addAction("Quit").triggered.connect(self.quit_requested)

        self._icon = QSystemTrayIcon(self)
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._on_activated)
        self.set_active(False)

    def show(self) -> None:
        self._icon.show()

    def hide(self) -> None:
        self._icon.hide()

    def set_active(self, active: bool) -> None:
        self._toggle.setText("Exit Focus" if active else "Enter Focus")
        self._icon.setIcon(tray_icon(active))
        self._icon.setToolTip(f"{APP_NAME}: on" if active else APP_NAME)

    def sync(self, config: Config) -> None:
        """Reflect settings that may have changed elsewhere."""
        for actions, current in (
            (self._environment, config.focus.environment),
            (self._tracking, config.focus.tracking),
            (self._animation, config.animation.name),
        ):
            if current in actions:
                actions[current].setChecked(True)
        self._startup.setChecked(config.general.launch_at_startup)

    def warn(self, message: str) -> None:
        """Reserved for real problems; normal operation never shows a notification."""
        self._icon.showMessage(APP_NAME, message, QSystemTrayIcon.MessageIcon.Warning)

    def _submenu(self, title: str, entries, signal) -> dict[object, QAction]:
        menu = self._menu.addMenu(title)
        menu.setStyleSheet(menu_style())
        group = QActionGroup(menu)
        actions = {}
        for value, text in entries:
            action = menu.addAction(text)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, v=value: signal.emit(v))
            actions[value] = action
        return actions

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.settings_requested.emit()
