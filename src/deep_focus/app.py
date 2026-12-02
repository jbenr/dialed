"""Application wiring."""

from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from deep_focus import APP_ID, APP_NAME, __version__
from deep_focus.config.models import Config, HotkeyConfig
from deep_focus.config.storage import ConfigStore
from deep_focus.core.focus_manager import FocusManager
from deep_focus.core.planner import Tracking
from deep_focus.core.state import FocusState
from deep_focus.overlays.manager import OverlayManager
from deep_focus.platform.windows import startup
from deep_focus.platform.windows.hotkeys import EMERGENCY, HotkeyService
from deep_focus.platform.windows.system_events import SystemEvents, on_battery
from deep_focus.rendering.engine import EngineSettings, RenderEngine
from deep_focus.rendering.registry import Registry
from deep_focus.ui.icons import app_icon
from deep_focus.ui.settings import SettingsWindow
from deep_focus.ui.tray import Tray

log = logging.getLogger(__name__)

_SAVE_DELAY_MS = 400


class DeepFocusApp(QObject):
    """Owns every long-lived object and connects them."""

    def __init__(self, store: ConfigStore | None = None):
        super().__init__()
        self.store = store or ConfigStore()
        self.config: Config = self.store.load()
        self.registry = Registry.discover()
        self.config.animation.name = self.registry.resolve(self.config.animation.name)
        self._settings: SettingsWindow | None = None
        self._closed = False

        self.engine = RenderEngine(self.registry, parent=self)
        self.engine.failed.connect(self._on_graphics_failed)
        self.engine.shader_failed.connect(self._on_shader_failed)
        self.overlays = OverlayManager(self.engine, parent=self)
        self.focus = FocusManager(self.config, self.overlays, parent=self)
        self.focus.state_changed.connect(self._on_state)
        self.focus.error.connect(self._on_focus_error)

        self.system = SystemEvents(self)
        self.system.displays_changed.connect(self.focus.monitors_changed)
        self.system.session_locked.connect(self._on_locked)
        self.system.session_unlocked.connect(self._on_unlocked)
        self.system.suspending.connect(lambda: self.engine.pause("sleep", True))
        self.system.resumed.connect(self._on_resumed)
        self.system.power_source_changed.connect(self._push_engine_settings)
        self.system.show_requested.connect(self.open_settings)
        self.system.session_ending.connect(self.shutdown)

        self.hotkeys = HotkeyService(self)
        self.hotkeys.pressed.connect(self._on_hotkey)

        self.tray = Tray([(a.id, a.name) for a in self.registry.animations], parent=self)
        self.tray.toggle_requested.connect(self.toggle_focus)
        self.tray.environment_chosen.connect(
            lambda v: self.change(lambda c: setattr(c.focus, "environment", v))
        )
        self.tray.tracking_chosen.connect(
            lambda v: self.change(lambda c: setattr(c.focus, "tracking", v))
        )
        self.tray.animation_chosen.connect(
            lambda v: self.change(lambda c: setattr(c.animation, "name", v))
        )
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.startup_toggled.connect(
            lambda v: self.change(lambda c: setattr(c.general, "launch_at_startup", v))
        )
        self.tray.about_requested.connect(self._show_about)
        self.tray.quit_requested.connect(QApplication.quit)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(_SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self._save)

    # -- lifecycle ------------------------------------------------------------

    def start(self, *, show_settings: bool) -> None:
        # The registry is the truth for startup; the user may have changed it elsewhere.
        self.config.general.launch_at_startup = startup.is_enabled()
        self.tray.sync(self.config)
        self.tray.show()
        self._push_engine_settings()
        self.engine.start()
        self.hotkeys.start()
        self._report_hotkeys(self.apply_hotkeys())
        if show_settings:
            self.open_settings()

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        log.info("Shutting down")
        self.focus.emergency_exit()
        if self._save_timer.isActive():
            self._save()
        if self._settings:
            self._settings.close()
        self.hotkeys.stop()
        self.engine.stop()
        self.system.close()
        self.tray.hide()

    def toggle_focus(self) -> None:
        if not self.focus.engaged and {EMERGENCY, "toggle"} <= self.hotkeys.errors.keys():
            # Never cover the desktop without a keyboard way out.
            self.tray.warn("Focus mode needs a working shortcut. See Settings, Shortcuts.")
            return
        self.focus.toggle()

    # -- configuration --------------------------------------------------------

    def change(self, mutate) -> None:
        """Apply a settings change everywhere it matters and persist it."""
        before_startup = self.config.general.launch_at_startup
        before_hotkeys = HotkeyConfig(**vars(self.config.hotkeys))
        mutate(self.config)
        if self.config.general.launch_at_startup != before_startup:
            self._apply_startup()
        if self.config.hotkeys != before_hotkeys:
            self.apply_hotkeys()
        self._push_engine_settings()
        self.focus.apply_config()
        self.tray.sync(self.config)
        if self._settings:
            self._settings.sync()
        self._save_timer.start()

    def reset_to_defaults(self) -> None:
        def mutate(config: Config) -> None:
            fresh = Config()
            for section in ("general", "focus", "animation", "performance", "hotkeys", "monitors"):
                setattr(config, section, getattr(fresh, section))

        self.change(mutate)

    def apply_hotkeys(self) -> dict[str, str]:
        return self.hotkeys.apply(vars(self.config.hotkeys))

    def suspend_hotkeys(self) -> None:
        """While a shortcut is being recorded, only the emergency exit stays registered."""
        self.hotkeys.apply({EMERGENCY: self.config.hotkeys.emergency_exit})

    def _apply_startup(self) -> None:
        try:
            startup.set_enabled(self.config.general.launch_at_startup)
        except OSError as exc:
            log.exception("Could not change startup registration")
            self.config.general.launch_at_startup = startup.is_enabled()
            self.tray.warn(f"Could not change startup registration: {exc}")

    def _save(self) -> None:
        self._save_timer.stop()
        try:
            self.store.save(self.config)
        except OSError:
            log.exception("Could not save the configuration")

    def _push_engine_settings(self) -> None:
        animation, performance = self.config.animation, self.config.performance
        saving = performance.battery_saver and on_battery()
        self.engine.configure(
            EngineSettings(
                animation=animation.name,
                speed=animation.speed,
                brightness=animation.brightness,
                intensity=animation.intensity,
                palette=animation.palette,
                continuous=animation.continuous,
                fps=min(15, performance.target_fps) if saving else performance.target_fps,
                scale=performance.resolution_scale * (0.66 if saving else 1.0),
                adaptive=performance.adaptive_quality,
                transition=self.config.focus.transition_ms / 1000,
                overrides={
                    key: (value.animation, value.brightness)
                    for key, value in self.config.monitors.overrides.items()
                },
            )
        )

    # -- events ---------------------------------------------------------------

    def _on_hotkey(self, name: str) -> None:
        if name == EMERGENCY:
            self.focus.emergency_exit()
            self.hotkeys.acknowledge_emergency()
        elif name == "toggle":
            self.toggle_focus()
        elif name == "next_monitor":
            self.focus.cycle_monitor(1)
        elif name == "previous_monitor":
            self.focus.cycle_monitor(-1)
        elif name == "next_animation":
            following = self.registry.after(self.config.animation.name)
            self.change(lambda c: setattr(c.animation, "name", following))
        elif name == "toggle_lock":
            locked = self.config.focus.tracking is Tracking.LOCKED
            tracking = Tracking.DYNAMIC if locked else Tracking.LOCKED
            self.change(lambda c: setattr(c.focus, "tracking", tracking))

    def _on_state(self, state: FocusState) -> None:
        self.tray.set_active(self.focus.engaged)
        if self._settings:
            self._settings.set_focus_state(state)

    def _on_locked(self) -> None:
        if self.config.performance.pause_on_lock:
            self.engine.pause("lock", True)

    def _on_unlocked(self) -> None:
        self.engine.pause("lock", False)
        self.focus.monitors_changed()

    def _on_resumed(self) -> None:
        self.engine.pause("sleep", False)
        self._push_engine_settings()
        # Displays re-enumerate for a moment after waking.
        QTimer.singleShot(1500, self.focus.monitors_changed)

    def _on_graphics_failed(self, message: str) -> None:
        log.error("Graphics unavailable: %s", message)
        self.overlays.disable_renderer()
        self.tray.warn("Animations are unavailable, so ambient monitors will be black.")

    def _on_shader_failed(self, animation: str, message: str) -> None:
        log.error("Shader %s failed:\n%s", animation, message)
        self.tray.warn(f"The animation “{animation}” could not be loaded; showing black.")

    def _on_focus_error(self, message: str) -> None:
        self.tray.warn(f"Focus mode was closed after a problem: {message}")

    def _report_hotkeys(self, errors: dict[str, str]) -> None:
        if errors:
            from deep_focus.ui.labels import HOTKEYS

            names = ", ".join(HOTKEYS[n] for n in errors)
            self.tray.warn(f"Some shortcuts are unavailable: {names}. See Settings, Shortcuts.")

    # -- windows --------------------------------------------------------------

    def open_settings(self) -> None:
        if self._settings is None:
            self._settings = SettingsWindow(self)
            self._settings.closed.connect(self._on_settings_closed)
        window = self._settings
        window.present()
        self.focus.set_companion(int(window.winId()), True)

    def _on_settings_closed(self) -> None:
        window, self._settings = self._settings, None
        if window:
            self.focus.set_companion(int(window.winId()), False)
            window.deleteLater()

    def _show_about(self) -> None:
        box = QMessageBox()
        box.setWindowTitle(f"About {APP_NAME}")
        box.setWindowIcon(app_icon(True))
        box.setIconPixmap(app_icon(True).pixmap(64, 64))
        box.setText(f"{APP_NAME} {__version__}")
        box.setInformativeText(
            "An immersive desktop focus environment.\nReleased under the MIT License."
        )
        hwnd = int(box.winId())
        self.focus.set_companion(hwnd, True)
        box.exec()
        self.focus.set_companion(hwnd, False)


def run(argv: list[str], *, show_settings: bool | None, started: float) -> int:
    qt = QApplication(argv)
    qt.setApplicationName(APP_NAME)
    qt.setApplicationVersion(__version__)
    qt.setWindowIcon(app_icon(True))
    qt.setQuitOnLastWindowClosed(False)
    app = DeepFocusApp()

    def on_exception(kind, value, traceback):
        log.critical("Unhandled exception", exc_info=(kind, value, traceback))
        app.focus.emergency_exit()  # never leave overlays behind a broken application

    sys.excepthook = on_exception
    qt.aboutToQuit.connect(app.shutdown)
    if show_settings is None:
        show_settings = not app.config.general.start_minimized
    app.start(show_settings=show_settings)
    log.info("%s %s ready in %.0f ms", APP_ID, __version__, (time.perf_counter() - started) * 1e3)
    try:
        return qt.exec()
    finally:
        app.shutdown()
