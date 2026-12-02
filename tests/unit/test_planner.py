import pytest
from test_geometry import DESK, LEFT, MAIN, TALL, monitor

from deep_focus.core.planner import (
    CORNER_RADIUS,
    Environment,
    LitWindow,
    Opening,
    Role,
    assign_roles,
    cycle_monitor,
    follow_monitor,
    openings_for,
)
from deep_focus.geometry import Rect


class TestRoles:
    @pytest.mark.parametrize(
        ("environment", "active", "other"),
        [
            (Environment.DEEP, Role.FOCUSED, Role.AMBIENT),
            (Environment.SOFT, Role.FOCUSED, Role.DIMMED),
            (Environment.AMBIENT, Role.CLEAR, Role.AMBIENT),
        ],
    )
    def test_environments(self, environment, active, other):
        roles = assign_roles(DESK, "main", environment)
        assert roles == {"main": active, "left": other, "tall": other}

    def test_excluded_wins_even_for_the_active_monitor(self):
        roles = assign_roles(DESK, "main", Environment.DEEP, ["main", "tall"])
        assert roles == {"main": Role.EXCLUDED, "tall": Role.EXCLUDED, "left": Role.AMBIENT}

    def test_single_monitor(self):
        assert assign_roles([MAIN], "main", Environment.DEEP) == {"main": Role.FOCUSED}

    def test_without_active_monitor(self):
        assert set(assign_roles(DESK, None, Environment.DEEP).values()) == {Role.AMBIENT}


class TestCycling:
    def test_wraps_in_both_directions(self):
        assert cycle_monitor(DESK, "left", 1) is MAIN
        assert cycle_monitor(DESK, "tall", 1) is LEFT
        assert cycle_monitor(DESK, "left", -1) is TALL

    def test_skips_excluded(self):
        assert cycle_monitor(DESK, "left", 1, ["main"]) is TALL

    def test_from_an_excluded_monitor(self):
        assert cycle_monitor(DESK, "main", 1, ["main"]) is LEFT
        assert cycle_monitor(DESK, "main", -1, ["main"]) is TALL

    def test_nothing_left(self):
        assert cycle_monitor(DESK, "main", 1, ["left", "main", "tall"]) is None

    def test_single_monitor_stays(self):
        assert cycle_monitor([MAIN], "main", 1) is MAIN


class TestFollow:
    def test_moves_with_the_window(self):
        assert follow_monitor(DESK, "main", Rect(-1500, 400, -500, 900)) is LEFT

    def test_stays_while_on_the_same_monitor(self):
        assert follow_monitor(DESK, "main", Rect(100, 100, 900, 900)) is None

    def test_hysteresis_at_the_bezel(self):
        assert follow_monitor(DESK, "main", Rect(-305, 300, 295, 900)) is None
        assert follow_monitor(DESK, "main", Rect(-400, 300, 200, 900)) is LEFT

    def test_never_to_an_excluded_monitor(self):
        assert follow_monitor(DESK, "main", Rect(-1500, 400, -500, 900), ["left"]) is None

    def test_unknown_or_empty_bounds(self):
        assert follow_monitor(DESK, "main", None) is None
        assert follow_monitor(DESK, "main", Rect(0, 0, 0, 0)) is None

    def test_after_the_active_monitor_was_unplugged(self):
        assert follow_monitor([LEFT, MAIN], "tall", Rect(100, 100, 900, 900)) is MAIN


class TestOpenings:
    def test_local_coordinates_on_negative_monitor(self):
        result = openings_for(LEFT, [LitWindow(Rect(-1900, 300, -1000, 900))])
        assert result == (Opening(Rect(20, 88, 920, 688)),)

    def test_clipped_to_the_monitor(self):
        (opening,) = openings_for(MAIN, [LitWindow(Rect(-100, -100, 5000, 5000), rounded=True)])
        assert opening.rect == Rect(0, 0, 3440, 1440)
        assert opening.radius == 0, "cut-off corners are square"

    def test_window_elsewhere(self):
        assert openings_for(TALL, [LitWindow(Rect(100, 100, 200, 200))]) == ()

    def test_rounding_follows_monitor_dpi(self):
        hidpi = monitor("hidpi", 0, 0, 3840, 2160, 192)
        (opening,) = openings_for(hidpi, [LitWindow(Rect(10, 10, 500, 500), rounded=True)])
        assert opening.radius == 2 * CORNER_RADIUS

    def test_several_windows(self):
        lit = [LitWindow(Rect(10, 10, 50, 50)), LitWindow(Rect(-50, 300, 60, 400))]
        assert len(openings_for(MAIN, lit)) == 2
        assert openings_for(LEFT, lit) == (Opening(Rect(1870, 88, 1920, 188)),)

    def test_covering_windows_keep_their_order(self):
        lit = [LitWindow(Rect(10, 10, 90, 90)), LitWindow(Rect(50, 50, 99, 99), lit=False)]
        assert [o.lit for o in openings_for(MAIN, lit)] == [True, False]

    def test_nothing_lit(self):
        assert openings_for(MAIN, []) == ()
