"""Phase 1 and 3 behaviour, verified against real windows and real screen pixels."""

from __future__ import annotations

import time

import pytest
from conftest import hit, overlay_windows, rect_of

from deep_focus.core.planner import Environment, InputPolicy, Role, Tracking
from deep_focus.core.state import FocusState
from deep_focus.geometry import spatial_order
from deep_focus.platform.windows import api, windows

WHITE, GREEN, RED, BLUE = (255, 255, 255), (0, 200, 0), (220, 0, 0), (0, 0, 220)


def near(actual, expected, tolerance=3):
    return all(abs(a - e) <= tolerance for a, e in zip(actual, expected, strict=True))


def dimmed(color, opacity=0.85):
    return tuple(round(c * (1 - round(opacity * 255) / 255)) for c in color)


@pytest.fixture
def scene(target, bystander, monitors, foreground, screen):
    """White backdrop with a green application on every monitor; returns a lookup."""

    class Scene:
        order = spatial_order(monitors)
        apps: dict = {}  # noqa: RUF012
        spots: dict = {}  # noqa: RUF012

        def back(self, monitor):  # a point on the backdrop, outside the application
            x, y = self.spots[monitor.id]
            return x + 10, y + 10

        def inside(self, monitor):
            b = windows.window_bounds(self.apps[monitor.id])
            return (b.left + b.right) // 2, (b.top + b.bottom) // 2

    s = Scene()
    s.apps, s.spots = {}, {}
    for index, monitor in enumerate(s.order):
        x = monitor.bounds.left + (monitor.bounds.width - 900) // 2
        y = monitor.bounds.top + (monitor.bounds.height - 600) // 2
        # From another process: same-process popups count as part of the application.
        bystander.create(f"back{index}", (x, y, 900, 600), WHITE, kind="backdrop")
        s.apps[monitor.id] = target.create(f"app{index}", (x + 200, y + 150, 500, 300), GREEN)
        s.spots[monitor.id] = (x, y)
        time.sleep(0.05)
    time.sleep(0.5)  # window opening animations
    for monitor in s.order:
        if screen.pixel(*s.back(monitor)) != WHITE or screen.pixel(*s.inside(monitor)) != GREEN:
            pytest.skip(f"another window is covering the test scene on {monitor.name}")
    return s


def enter(focus, foreground, hwnd, wait_until):
    foreground(hwnd)
    focus.toggle()
    assert focus.state in (FocusState.ENTERING, FocusState.ACTIVE)
    assert wait_until(lambda: focus.state is FocusState.ACTIVE)


def leave(focus, wait_until):
    focus.toggle()
    assert wait_until(lambda: focus.state is FocusState.DISABLED)


def test_isolates_the_application_on_every_monitor(
    focus, scene, foreground, wait, wait_until, screen
):
    before_fg = api.GetForegroundWindow()
    geometry = {h: rect_of(h) for h in scene.apps.values()}
    for monitor in scene.order:
        enter(focus, foreground, scene.apps[monitor.id], wait_until)
        wait(0.1)
        roles = focus.roles()
        assert roles[monitor.id] is Role.FOCUSED
        assert near(screen.pixel(*scene.inside(monitor)), GREEN), "application must stay bright"
        assert near(screen.pixel(*scene.back(monitor)), dimmed(WHITE)), "background must dim"
        for other in scene.order:
            if other.id != monitor.id:
                assert roles[other.id] is Role.AMBIENT
                for x, y in (
                    (other.bounds.left, other.bounds.top),
                    (other.bounds.right - 1, other.bounds.bottom - 1),
                    scene.back(other),
                    scene.inside(other),
                ):
                    assert screen.pixel(x, y) == (0, 0, 0), "ambient monitor must be covered"
        leave(focus, wait_until)
        wait(0.1)
        assert overlay_windows() == []
        assert screen.pixel(*scene.back(monitor)) == WHITE
    assert {h: rect_of(h) for h in scene.apps.values()} == geometry, "windows must not move"
    assert api.GetForegroundWindow() == before_fg, "focus must not be stolen"


def test_opening_is_pixel_exact(focus, scene, foreground, wait, wait_until, screen):
    """No dark seam on the application, no bright seam around it."""
    monitor = scene.order[0]
    hwnd = scene.apps[monitor.id]
    enter(focus, foreground, hwnd, wait_until)
    wait(0.1)
    b = windows.window_bounds(hwnd)
    mid_x, mid_y = (b.left + b.right) // 2, (b.top + b.bottom) // 2
    dark = dimmed(WHITE)
    # Just outside: the dimmed backdrop, possibly darker still from the window's shadow.
    for x, y in ((b.left - 2, mid_y), (b.right + 1, mid_y), (mid_x, b.bottom + 1)):
        assert max(screen.pixel(x, y)) <= max(dark) + 2, f"bright seam at {(x, y)}"
    # Just inside the one-pixel border: untouched application colour.
    for x, y in ((b.left + 2, mid_y), (b.right - 3, mid_y), (mid_x, b.bottom - 3)):
        assert near(screen.pixel(x, y), GREEN), f"dark seam at {(x, y)}"


@pytest.mark.monitors(2)
def test_input_reaches_the_application_and_dimmed_windows(
    focus, scene, foreground, wait, wait_until
):
    monitor = scene.order[1]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    wait(0.05)
    assert hit(*scene.inside(monitor)) == scene.apps[monitor.id]
    assert windows.class_name(hit(*scene.back(monitor))) == "DeepFocusTestTarget"


@pytest.mark.monitors(2)
def test_protected_and_pass_through_policies(focus, config, scene, foreground, wait, wait_until):
    monitor, other = scene.order[0], scene.order[1]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    wait(0.05)
    assert windows.class_name(hit(*scene.inside(other))) == "DeepFocusOverlay"
    config.focus.ambient_input_policy = InputPolicy.PASS_THROUGH
    focus.apply_config()
    wait(0.3)
    assert hit(*scene.inside(other)) == scene.apps[other.id]
    focus.toggle()
    config.focus.ambient_input_policy = InputPolicy.PROTECTED
    assert wait_until(lambda: focus.state is FocusState.DISABLED)


@pytest.mark.monitors(2)
def test_input_returns_the_moment_exit_begins(focus, scene, foreground, wait, wait_until):
    monitor, other = scene.order[0], scene.order[-1]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    focus.toggle()
    assert hit(*scene.inside(other)) == scene.apps[other.id]
    assert wait_until(lambda: focus.state is FocusState.DISABLED)


def test_overlays_are_invisible_to_alt_tab_and_taskbar(focus, scene, foreground, wait_until):
    enter(focus, foreground, scene.apps[scene.order[0].id], wait_until)
    found = overlay_windows()
    assert found
    for hwnd in found:
        ex = api.GetWindowLongPtrW(hwnd, api.GWL_EXSTYLE)
        assert ex & api.WS_EX_TOOLWINDOW and ex & api.WS_EX_NOACTIVATE
        assert not ex & api.WS_EX_APPWINDOW
        assert ex & api.WS_EX_TOPMOST
        assert not api.GetWindowLongPtrW(hwnd, api.GWL_STYLE) & api.WS_CAPTION


def test_opening_follows_movement_and_resizing(
    focus, scene, target, foreground, wait, wait_until, screen
):
    monitor = scene.order[-1]
    index = scene.order.index(monitor)
    hwnd = scene.apps[monitor.id]
    enter(focus, foreground, hwnd, wait_until)
    x, y = scene.spots[monitor.id]
    old_inside = scene.inside(monitor)
    target.call("move", name=f"app{index}", x=x + 20, y=y + 20, width=240, height=200)
    assert wait_until(lambda: near(screen.pixel(*scene.inside(monitor)), GREEN))
    assert wait_until(lambda: near(screen.pixel(*old_inside), dimmed(WHITE)))


def test_movement_latency(focus, scene, target, foreground, wait, wait_until, capsys):
    """How far the opening trails a window moving at 1200 px/s."""
    monitor = scene.order[-1]
    index = scene.order.index(monitor)
    hwnd = scene.apps[monitor.id]
    enter(focus, foreground, hwnd, wait_until)
    x, y = scene.spots[monitor.id]
    target.call("move", name=f"app{index}", x=x, y=y + 100, width=300, height=200)
    wait(0.2)
    lags = []
    target.send("slide", name=f"app{index}", x=x, y=y + 100, dx=12, steps=45, delay=0.010)
    end = time.perf_counter() + 0.8
    while time.perf_counter() < end:
        wait(0.004)
        lit = focus._lit[0].bounds.left if focus._lit else None
        if lit is not None:
            lags.append(abs(windows.window_bounds(hwnd).left - lit))
    target.receive()
    wait(0.1)
    assert focus._lit[0].bounds == windows.window_bounds(hwnd)
    with capsys.disabled():
        print(f"\n  spotlight lag: mean {sum(lags) / len(lags):.1f} px, max {max(lags)} px")
    assert sum(lags) / len(lags) < 12


def test_maximized_application(focus, scene, target, foreground, wait, wait_until, screen):
    monitor = scene.order[0]
    target.call("show", name="app0", state="maximize")
    wait(0.5)
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    wait(0.1)
    work = monitor.work_area
    for px, py in (
        ((work.left + work.right) // 2, (work.top + work.bottom) // 2),
        (work.left + 3, work.bottom - 4),
        (work.right - 4, work.bottom - 4),
    ):
        assert near(screen.pixel(px, py), GREEN), f"{(px, py)}"
    leave(focus, wait_until)
    assert api.IsZoomed(scene.apps[monitor.id]), "must still be maximized"
    target.call("show", name="app0", state="restore")


def test_minimize_and_restore(focus, scene, target, foreground, wait, wait_until, screen):
    monitor = scene.order[0]
    inside = scene.inside(monitor)
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    target.call("show", name="app0", state="minimize")
    assert wait_until(lambda: near(screen.pixel(*inside), dimmed(WHITE)))
    target.call("show", name="app0", state="restore")
    assert wait_until(lambda: near(screen.pixel(*inside), GREEN))


def test_owned_dialog_is_lit(focus, scene, target, foreground, wait, wait_until, screen):
    """A non-topmost dialog reaching outside its owner must not be dimmed."""
    monitor = scene.order[0]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    x, y = scene.spots[monitor.id]
    dialog = target.create(
        "dialog", (x + 20, y + 380, 300, 180), BLUE, kind="dialog", owner="app0"
    )
    b = windows.window_bounds(dialog)
    point = (b.left + 30, b.bottom - 30)  # outside the owner's bounds
    assert wait_until(lambda: near(screen.pixel(*point), BLUE)), screen.pixel(*point)
    foreground(dialog)  # focus moves into the dialog; the owner stays lit too
    focus._foreground_timer.start()
    wait(0.2)
    assert near(screen.pixel(*scene.inside(monitor)), GREEN)
    target.call("destroy", name="dialog")
    assert wait_until(lambda: near(screen.pixel(*point), dimmed(WHITE)))


@pytest.mark.monitors(2)
def test_dialog_on_another_monitor_is_never_hidden(
    focus, scene, target, foreground, wait, wait_until, screen
):
    home, away = scene.order[1], scene.order[0]
    enter(focus, foreground, scene.apps[home.id], wait_until)
    x, y = scene.spots[away.id]
    dialog = target.create(
        "dialog", (x + 250, y + 200, 300, 180), BLUE, kind="dialog", owner="app1"
    )
    foreground(dialog)
    focus._foreground_timer.start()
    b = windows.window_bounds(dialog)
    point = ((b.left + b.right) // 2, b.bottom - 30)
    assert wait_until(lambda: near(screen.pixel(*point), BLUE)), "modal dialog was hidden"
    assert focus.active_monitor_id == away.id


def test_popup_menu_above_overlay(focus, scene, target, foreground, wait, wait_until, screen):
    """A menu opened during focus mode shows fully, without a bright box around it."""
    monitor = scene.order[0]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    x, y = scene.spots[monitor.id]
    target.create("menu", (x + 40, y + 60, 120, 200), RED, kind="menu", owner="app0")
    wait(0.2)
    assert near(screen.pixel(x + 100, y + 120), RED)
    assert near(screen.pixel(x + 20, y + 120), dimmed(WHITE))
    # Even if the overlays return to the front (the taskbar was raised), it stays lit.
    focus._overlays.raise_all()
    focus._refresh_windows()
    wait(0.1)
    assert near(screen.pixel(x + 100, y + 120), RED)


def test_dynamic_focus_moves_within_a_monitor(
    focus, scene, target, foreground, wait, wait_until, screen
):
    monitor = scene.order[0]
    x, y = scene.spots[monitor.id]
    second = target.create("second", (x + 20, y + 20, 160, 120), RED)
    b = windows.window_bounds(second)
    inside = ((b.left + b.right) // 2, b.bottom - 20)
    wait(0.4)
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    wait(0.1)
    assert near(screen.pixel(*inside), dimmed(RED))
    foreground(second)
    focus._foreground_timer.start()
    outside = (x + 880, y + 580)
    steady = []
    end = time.perf_counter() + 0.5
    while time.perf_counter() < end:
        wait(0.01)
        steady.append(screen.pixel(*outside)[0])
    expected = dimmed(WHITE)[0]
    assert max(abs(v - expected) for v in steady) <= 3, "background must not pulse"
    assert near(screen.pixel(*inside), RED)
    assert near(screen.pixel(*scene.inside(monitor)), dimmed(GREEN))


@pytest.mark.monitors(2)
def test_dynamic_focus_switches_monitor_without_exposing_desktop(
    focus, config, scene, foreground, wait, wait_until, screen
):
    config.focus.transition_ms = 400
    first, second = scene.order[0], scene.order[1]
    enter(focus, foreground, scene.apps[first.id], wait_until)
    foreground(scene.apps[second.id])
    focus._foreground_timer.start()
    limit = dimmed(WHITE)[0] + 3
    end = time.perf_counter() + 0.8
    while time.perf_counter() < end:
        wait(0.008)
        for monitor in (first, second):
            value = screen.pixel(*scene.back(monitor))[0]
            assert value <= limit, f"desktop flashed at brightness {value}"
    assert focus.active_monitor_id == second.id
    assert near(screen.pixel(*scene.inside(second)), GREEN)
    assert screen.pixel(*scene.inside(first)) == (0, 0, 0)


@pytest.mark.monitors(2)
def test_window_dragged_to_another_monitor(
    focus, scene, target, foreground, wait, wait_until, screen
):
    first, second = scene.order[0], scene.order[1]
    enter(focus, foreground, scene.apps[first.id], wait_until)
    x, y = scene.spots[second.id]
    target.call("front", name="app0")  # a dragged window is always frontmost
    target.call("move", name="app0", x=x + 50, y=y + 50, width=300, height=200)
    assert wait_until(lambda: focus.active_monitor_id == second.id)
    b = windows.window_bounds(scene.apps[first.id])
    point = ((b.left + b.right) // 2, b.bottom - 20)
    assert wait_until(lambda: near(screen.pixel(*point), GREEN))


@pytest.mark.monitors(2)
def test_locked_focus(focus, config, scene, target, foreground, wait, wait_until, screen):
    config.focus.tracking = Tracking.LOCKED
    first, second = scene.order[0], scene.order[1]
    enter(focus, foreground, scene.apps[first.id], wait_until)
    foreground(scene.apps[second.id])
    focus._foreground_timer.start()
    wait(0.9)
    assert focus.active_monitor_id == first.id, "locked focus must ignore other windows"
    target.call("destroy", name="app0")
    assert wait_until(lambda: focus.state is FocusState.DISABLED), "must exit when it closes"
    assert overlay_windows() == []


@pytest.mark.monitors(2)
def test_dynamic_focus_survives_closing_the_window(
    focus, scene, target, foreground, wait, wait_until
):
    enter(focus, foreground, scene.apps[scene.order[0].id], wait_until)
    foreground(None)
    target.call("destroy", name="app0")
    wait(0.5)
    assert focus.engaged
    foreground(scene.apps[scene.order[1].id])
    assert wait_until(lambda: focus.active_monitor_id == scene.order[1].id)


@pytest.mark.monitors(2)
def test_soft_focus_and_ambient_only(focus, config, scene, foreground, wait, wait_until, screen):
    first, second = scene.order[0], scene.order[1]
    config.focus.environment = Environment.SOFT
    enter(focus, foreground, scene.apps[first.id], wait_until)
    wait(0.1)
    assert near(screen.pixel(*scene.back(first)), dimmed(WHITE))
    assert near(screen.pixel(*scene.back(second)), dimmed(WHITE, 0.75))
    config.focus.environment = Environment.AMBIENT
    focus.apply_config()
    wait(0.4)
    assert screen.pixel(*scene.back(first)) == WHITE
    assert screen.pixel(*scene.back(second)) == (0, 0, 0)
    config.focus.environment = Environment.DEEP
    focus.apply_config()
    wait(0.4)
    assert near(screen.pixel(*scene.back(first)), dimmed(WHITE))


def test_live_dimming_change(focus, config, scene, foreground, wait, wait_until, screen):
    monitor = scene.order[0]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    for opacity in (0.0, 1.0, 0.5):
        config.focus.background_opacity = opacity
        focus.apply_config()
        wait(0.35)
        assert near(screen.pixel(*scene.back(monitor)), dimmed(WHITE, opacity))
        assert near(screen.pixel(*scene.inside(monitor)), GREEN)


@pytest.mark.monitors(2)
def test_excluded_monitor_is_left_alone(
    focus, config, scene, foreground, wait, wait_until, screen
):
    first, excluded = scene.order[0], scene.order[-1]
    config.monitors.excluded = [excluded.id]
    enter(focus, foreground, scene.apps[first.id], wait_until)
    wait(0.1)
    assert screen.pixel(*scene.back(excluded)) == WHITE
    foreground(scene.apps[excluded.id])  # using it does not disturb the spotlight
    focus._foreground_timer.start()
    wait(0.3)
    assert focus.active_monitor_id == first.id


@pytest.mark.monitors(3)
def test_cycle_monitors(focus, scene, foreground, wait, wait_until):
    ids = [m.id for m in scene.order]
    enter(focus, foreground, scene.apps[ids[0]], wait_until)
    for expected in (ids[1], ids[2], ids[0]):
        focus.cycle_monitor(1)
        wait(0.9)  # long enough for a reconciliation pass to have its say
        assert focus.active_monitor_id == expected
    focus.cycle_monitor(-1)
    assert focus.active_monitor_id == ids[2]


def test_rapid_toggling(focus, config, scene, foreground, wait, wait_until):
    config.focus.transition_ms = 200
    foreground(scene.apps[scene.order[0].id])
    for delay in (0, 0.01, 0.05, 0.1, 0.19, 0, 0, 0.03, 0.15, 0.02):
        focus.toggle()
        wait(delay)
    if focus.engaged:
        focus.toggle()
    assert wait_until(lambda: focus.state is FocusState.DISABLED)
    assert overlay_windows() == []


def test_emergency_exit_is_immediate(focus, config, scene, foreground, wait, wait_until):
    config.focus.transition_ms = 1500
    for delay in (0.0, 0.3, 2.0):  # during and after the transition
        foreground(scene.apps[scene.order[0].id])
        focus.activate()
        wait(delay)
        started = time.perf_counter()
        focus.emergency_exit()
        elapsed = (time.perf_counter() - started) * 1000
        assert overlay_windows() == []
        assert focus.state is FocusState.DISABLED
        assert elapsed < 100, f"emergency exit took {elapsed:.0f} ms"


def test_activation_latency(focus, scene, foreground, wait_until, capsys):
    samples = []
    for _ in range(5):
        enter(focus, foreground, scene.apps[scene.order[0].id], wait_until)
        samples.append(focus.last_activation_ms)
        leave(focus, wait_until)
    with capsys.disabled():
        print("\n  activation latency:", " ".join(f"{s:.1f}" for s in samples), "ms")
    assert max(samples) < 150


@pytest.mark.monitors(2)
def test_returns_above_always_on_top_windows(
    focus, scene, bystander, foreground, wait, wait_until, screen
):
    """Like the taskbar raising itself: overlays must come back on top, once or twice."""
    monitor = scene.order[0]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    x, y = scene.spots[scene.order[1].id]
    bystander.create("intruder", (x + 100, y + 50, 200, 100), RED, kind="topmost")
    assert wait_until(lambda: screen.pixel(x + 200, y + 100) == (0, 0, 0), 4)


def test_lost_overlay_exits_focus_mode(qt, config, scene, foreground, wait, wait_until):
    from deep_focus.core.focus_manager import FocusManager
    from deep_focus.overlays.manager import OverlayManager

    manager = FocusManager(config, OverlayManager(None))
    errors = []
    manager.error.connect(errors.append)
    foreground(scene.apps[scene.order[0].id])
    manager.activate()
    wait(0.4)
    api.DestroyWindow(overlay_windows()[0])
    assert wait_until(lambda: manager.state is FocusState.DISABLED)
    assert errors and overlay_windows() == []


@pytest.mark.monitors(3)
def test_monitor_unplugged_and_replugged(
    focus, scene, monitors, foreground, wait, wait_until, screen, monkeypatch
):
    """Simulated at the enumeration level; real cables are on the manual checklist."""
    from deep_focus.core import focus_manager

    first, second, third = scene.order
    enter(focus, foreground, scene.apps[first.id], wait_until)
    count = len(overlay_windows())

    remaining = [m for m in monitors if m.id != third.id]  # an ambient monitor goes away
    monkeypatch.setattr(focus_manager, "enumerate_monitors", lambda: remaining)
    focus.monitors_changed()
    wait(0.1)
    assert focus.active_monitor_id == first.id
    assert len(overlay_windows()) == count - 1
    assert screen.pixel(*scene.back(third)) == WHITE, "no overlay may linger there"

    remaining = [second, third]  # now the active one, as the other returns
    monkeypatch.setattr(focus_manager, "enumerate_monitors", lambda: remaining)
    focus.monitors_changed()
    wait(0.1)
    assert focus.engaged and focus.active_monitor_id in {second.id, third.id}
    assert screen.pixel(*scene.back(first)) == WHITE

    monkeypatch.setattr(focus_manager, "enumerate_monitors", lambda: monitors)
    focus.monitors_changed()
    assert wait_until(lambda: focus.active_monitor_id == first.id), "returns to the application"
    leave(focus, wait_until)
    assert overlay_windows() == []


def test_all_displays_asleep(focus, scene, foreground, wait, wait_until, monkeypatch):
    from deep_focus.core import focus_manager

    enter(focus, foreground, scene.apps[scene.order[0].id], wait_until)
    monkeypatch.setattr(focus_manager, "enumerate_monitors", list)
    focus.monitors_changed()
    wait(0.1)
    assert focus.engaged, "nothing to do until a display returns"


def test_glow_strip_is_not_lit(focus, scene, target, foreground, wait, wait_until, screen):
    monitor = scene.order[0]
    x, y = scene.spots[monitor.id]
    target.create("glow", (x + 200, y + 460, 500, 10), BLUE, kind="glow", owner="app0")
    wait(0.2)
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    wait(0.1)
    assert max(screen.pixel(x + 450, y + 465)) <= max(dimmed(BLUE)) + 3


def test_locked_focus_dims_windows_in_front(
    focus, config, scene, target, bystander, foreground, wait, wait_until, screen
):
    """Another application covering part of the locked one stays entirely dim."""
    config.focus.tracking = Tracking.LOCKED
    monitor = scene.order[0]
    enter(focus, foreground, scene.apps[monitor.id], wait_until)
    x, y = scene.spots[monitor.id]
    other = bystander.create("other", (x + 60, y + 200, 360, 200), RED)  # overlaps the app
    foreground(other)
    focus._foreground_timer.start()
    inside_overlap = (x + 320, y + 320)
    outside = (x + 120, y + 320)
    assert wait_until(lambda: near(screen.pixel(*inside_overlap), dimmed(RED)))
    assert near(screen.pixel(*outside), dimmed(RED))
    b = windows.window_bounds(scene.apps[monitor.id])
    uncovered = (b.right - 40, b.bottom - 40)
    assert near(screen.pixel(*uncovered), GREEN), "the rest of the locked window stays lit"

    bystander.call("move", name="other", x=x + 20, y=y + 10, width=200, height=100)
    assert wait_until(lambda: near(screen.pixel(*inside_overlap), GREEN), 0.6), "reopens"
