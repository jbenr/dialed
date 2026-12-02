"""The settings window, driven through its real controls against a scratch configuration."""

from __future__ import annotations

import json
import winreg

import pytest
from test_live_app import running

from deep_focus.app import DeepFocusApp
from deep_focus.config.models import Config, MonitorOverride
from deep_focus.config.storage import ConfigStore
from deep_focus.core.planner import Environment, Tracking
from deep_focus.platform.windows import api, startup
from deep_focus.ui.widgets import Slider

SCRATCH_KEY = r"Software\DeepFocusTests"


@pytest.fixture(scope="module")
def module_patch():
    patch = pytest.MonkeyPatch()
    yield patch
    patch.undo()


@pytest.fixture(scope="module")
def app(qt, tmp_path_factory, module_patch):
    if running():
        pytest.skip("Deep Focus is already running")
    module_patch.setattr(startup, "_RUN_KEY", SCRATCH_KEY)
    winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, SCRATCH_KEY))
    store = ConfigStore(tmp_path_factory.mktemp("settings") / "config.json")
    defaults = Config()
    # Unusual keys, so that the suite neither needs nor blocks the real defaults.
    for index, name in enumerate(vars(defaults.hotkeys)):
        setattr(defaults.hotkeys, name, f"Ctrl+Alt+Shift+F{13 + index}")
    store.save(defaults)
    application = DeepFocusApp(store)
    application.start(show_settings=True)
    yield application
    application.shutdown()
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, SCRATCH_KEY)


@pytest.fixture
def window(app, wait):
    app.open_settings()
    wait(0.1)
    return app._settings


def saved(app, wait) -> dict:
    wait(0.6)  # saving is debounced
    return json.loads(app.store.path.read_text(encoding="utf-8"))


def page(window, title):
    button = next(b for b in window._nav.buttons() if b.text() == title)
    button.click()
    return window._stack.currentWidget()


def choose(combo, text):
    combo.setCurrentText(text)
    combo.activated.emit(combo.currentIndex())


def test_every_page_opens(window, wait):
    for button in window._nav.buttons():
        button.click()
        wait(0.05)
        assert window._stack.currentWidget().isVisible()


def test_changes_apply_and_persist(app, window, wait):
    general = page(window, "General")
    combos = [c for c in general.findChildren(type(window._override_animation.combo))]
    choose(combos[0], "Soft Focus")
    assert app.config.focus.environment is Environment.SOFT
    choose(combos[1], "Locked Focus")
    assert app.config.focus.tracking is Tracking.LOCKED
    data = saved(app, wait)
    assert (data["focus"]["environment"], data["focus"]["tracking"]) == ("soft", "locked")


def test_sliders(app, window, wait):
    focus = page(window, "Focus")
    background, inactive, transition = focus.findChildren(Slider)
    background.setValue(40)
    inactive.setValue(0)
    transition.setValue(4)
    assert app.config.focus.background_opacity == pytest.approx(0.40)
    assert app.config.focus.inactive_monitor_opacity == 0
    assert app.config.focus.transition_ms == 200
    assert isinstance(saved(app, wait)["focus"]["transition_ms"], int)


def test_other_pages_reflect_a_change(app, window):
    app.change(lambda c: setattr(c.focus, "tracking", Tracking.DYNAMIC))
    for title in ("General", "Focus"):
        combos = page(window, title).findChildren(type(window._override_animation.combo))
        assert any(c.currentText() == "Dynamic Focus" for c in combos)


def test_preview_renders_only_while_visible(app, window, wait, wait_until):
    page(window, "General")
    wait(0.2)
    frames = app.engine.stats.frames
    wait(0.3)
    assert app.engine.stats.frames == frames
    page(window, "Appearance")
    assert wait_until(lambda: app.engine.stats.frames > frames + 5)
    page(window, "General")


def test_startup_registration(app, window):
    switch = page(window, "General").findChildren(type(window._exclude.switch))[0]
    switch.click()
    assert startup.is_enabled()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SCRATCH_KEY) as key:
        command = winreg.QueryValueEx(key, "DeepFocus")[0]
    assert command.endswith("-m deep_focus --startup")
    switch.click()
    assert not startup.is_enabled()


def test_monitor_overrides(app, window, wait):
    page(window, "Monitors")
    monitor = window._selected_monitor
    window._exclude.switch.click()
    assert app.config.monitors.excluded == [monitor]
    assert not window._override_animation.isEnabled()
    window._exclude.switch.click()
    assert app.config.monitors.excluded == []
    choose(window._override_animation.combo, "Nebula")
    window._override_enabled.switch.click()
    assert app.config.monitors.overrides == {monitor: MonitorOverride("nebula", 0.25)}
    window._override_brightness.slider.setValue(48)
    assert app.config.monitors.overrides[monitor].brightness == pytest.approx(0.50)
    choose(window._override_animation.combo, "Same as others")
    window._override_enabled.switch.click()
    assert app.config.monitors.overrides == {}, "an empty override is dropped"


def test_hotkey_conflicts_are_reported_and_recoverable(app, window, wait):
    page(window, "Shortcuts")
    original = app.config.hotkeys.next_animation
    row, button = window._hotkey_rows["next_animation"]
    modifiers = api.MOD_CONTROL | api.MOD_ALT | api.MOD_SHIFT
    assert api.RegisterHotKey(None, 55, modifiers, 0x87)  # F24, held by "someone else"
    try:
        button.recorded.emit("Ctrl+Alt+Shift+F24")
        assert "next_animation" in app.hotkeys.errors
        assert row.hint.isVisible() and "in use" in row.hint.text()
    finally:
        api.UnregisterHotKey(None, 55)
    button.recorded.emit(app.config.hotkeys.toggle)
    assert "another Deep Focus shortcut" in app.hotkeys.errors["next_animation"]
    button.recorded.emit(original)
    assert app.hotkeys.errors == {} and not row.hint.isVisible()


def test_recording_suspends_hotkeys_but_never_the_emergency_exit(app, window):
    page(window, "Shortcuts")
    _, button = window._hotkey_rows["toggle"]
    button.click()
    assert button.isChecked()
    assert list(app.hotkeys._requested) == ["emergency_exit"]
    button.click()
    assert "toggle" in app.hotkeys._requested


def test_focus_mode_needs_a_way_out(app, window, monkeypatch):
    warnings = []
    monkeypatch.setattr(app.tray, "warn", warnings.append)
    monkeypatch.setattr(
        type(app.hotkeys), "errors", property(lambda s: {"toggle": "x", "emergency_exit": "x"})
    )
    app.toggle_focus()
    assert not app.focus.engaged and warnings


def test_reset_needs_confirmation(app, window):
    reset = next(
        b for b in window.findChildren(type(window._reset)) if b.text().startswith("Reset")
    )
    app.change(lambda c: setattr(c.animation, "name", "waves"))
    hotkeys = vars(app.config.hotkeys).copy()
    reset.click()
    assert app.config.animation.name == "waves", "one click must not reset"
    reset.click()
    assert app.config.animation.name == "deep_space"
    assert app.config.focus == Config().focus
    app.change(lambda c: [setattr(c.hotkeys, k, v) for k, v in hotkeys.items()])


def test_close_and_reopen(app, window, wait):
    page(window, "Appearance")
    wait(0.2)
    window.close()
    wait(0.1)
    assert app._settings is None
    frames = app.engine.stats.frames
    wait(0.3)
    assert app.engine.stats.frames == frames, "the preview must stop"
    app.open_settings()
    wait(0.1)
    assert app._settings.isVisible()
