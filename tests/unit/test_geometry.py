import pytest

from deep_focus.geometry import (
    Monitor,
    Rect,
    largest_overlap,
    spatial_order,
    virtual_bounds,
)


def monitor(name, left, top, width, height, dpi=96, primary=False):
    bounds = Rect.from_size(left, top, width, height)
    return Monitor(name, f"\\\\.\\{name}", name, bounds, bounds, dpi, primary)


#: The development workstation: ultrawide primary, portrait above-right, landscape left.
LEFT = monitor("left", -1920, 212, 1920, 1080)
MAIN = monitor("main", 0, 0, 3440, 1440, primary=True)
TALL = monitor("tall", 3440, -487, 1080, 1920)
DESK = [MAIN, TALL, LEFT]


class TestRect:
    def test_size_and_area(self):
        r = Rect(-10, -20, 30, 40)
        assert (r.width, r.height, r.area) == (40, 60, 2400)
        assert r.center == (10, 10)

    def test_inverted_is_empty(self):
        r = Rect(10, 10, 0, 0)
        assert r.empty and r.area == 0

    def test_edges_are_exclusive(self):
        r = Rect(0, 0, 10, 10)
        assert r.contains_point(0, 0) and not r.contains_point(10, 5)
        assert not r.intersects(Rect(10, 0, 20, 10))

    def test_intersect_across_negative_origin(self):
        assert Rect(-100, -100, 50, 50).intersect(Rect(-50, 0, 200, 200)) == Rect(-50, 0, 50, 50)

    def test_union_ignores_empty(self):
        r = Rect(-5, -5, 5, 5)
        assert Rect(0, 0, 0, 0).union(r) == r
        assert r.union(Rect(0, 0, 0, 0)) == r

    def test_relative_round_trip(self):
        r = Rect(-1900, 300, -1000, 900)
        local = r.relative_to(LEFT.bounds)
        assert local == Rect(20, 88, 920, 688)
        assert LEFT.to_desktop(local) == r == LEFT.to_desktop(LEFT.to_local(r))

    def test_distance(self):
        a = Rect(0, 0, 10, 10)
        assert a.distance_squared_to(Rect(5, 5, 20, 20)) == 0
        assert a.distance_squared_to(Rect(13, 14, 20, 20)) == 9 + 16


class TestVirtualDesktop:
    def test_bounds_with_negative_coordinates(self):
        assert virtual_bounds(DESK) == Rect(-1920, -487, 4520, 1440)

    def test_no_monitors(self):
        assert virtual_bounds([]).empty

    def test_spatial_order_is_left_to_right(self):
        assert [m.id for m in spatial_order(DESK)] == ["left", "main", "tall"]

    def test_spatial_order_of_stacked_monitors(self):
        top, bottom = monitor("top", 0, -1080, 1920, 1080), monitor("bottom", 0, 0, 1920, 1080)
        assert spatial_order([bottom, top]) == [top, bottom]


class TestLargestOverlap:
    @pytest.mark.parametrize(
        ("rect", "expected"),
        [
            (Rect(-1800, 300, -200, 1200), LEFT),
            (Rect(-200, 300, 400, 900), MAIN),  # 200 px left, 400 px main
            (Rect(-400, 300, 200, 900), LEFT),
            (Rect(3300, -400, 4400, 1400), TALL),
            (Rect(-1928, 204, 8, 1252), LEFT),  # maximized, borders spilling over
        ],
    )
    def test_window_spanning_monitors(self, rect, expected):
        assert largest_overlap(DESK, rect) is expected

    def test_offscreen_window_uses_nearest(self):
        assert largest_overlap(DESK, Rect(6000, 0, 6100, 100)) is TALL
        assert largest_overlap(DESK, Rect(-32000, -32000, -31800, -31900)) is LEFT

    def test_no_monitors(self):
        assert largest_overlap([], Rect(0, 0, 1, 1)) is None


class TestDpi:
    @pytest.mark.parametrize("dpi", [96, 120, 144, 168, 192, 288])
    def test_logical_round_trip_on_negative_monitor(self, dpi):
        m = monitor("m", -3840, -600, 3840, 2160, dpi)
        for point in ((-3840, -600), (-3840 + 3840, -600 + 2160), (-1234, 567)):
            assert m.point_to_physical(*m.point_to_logical(*point)) == pytest.approx(point)

    def test_origin_is_shared_by_both_spaces(self):
        m = monitor("m", -2560, 300, 2560, 1440, 144)
        assert m.point_to_logical(-2560, 300) == (-2560, 300)
        assert m.point_to_logical(-2560 + 1500, 300 + 750) == (-2560 + 1000, 300 + 500)

    def test_each_monitor_uses_its_own_scale(self):
        a, b = monitor("a", 0, 0, 3840, 2160, 192), monitor("b", 3840, 0, 1920, 1080, 96)
        assert (a.scale, b.scale) == (2.0, 1.0)
        assert (a.px(7), b.px(7)) == (14, 7)

    def test_portrait(self):
        assert TALL.portrait and not MAIN.portrait
