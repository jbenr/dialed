"""Coordinate types and conversions.

Deep Focus works in one coordinate system: **physical pixels on the virtual desktop**,
the space Win32 reports to a Per-Monitor-V2 aware process. Origin is the top-left of the
primary monitor; other monitors may sit at negative coordinates.

Two derived spaces exist, and this module is the only place that converts to them:

* *monitor-local* physical pixels, used by overlay window regions;
* *Qt logical* coordinates, used only to position the settings window. Qt anchors each
  screen at its physical top-left and scales the interior by that screen's own factor,
  so the conversion must use the DPI of the monitor involved, never the primary's.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

BASE_DPI = 96


@dataclass(frozen=True, slots=True)
class Rect:
    """Half-open rectangle: ``right`` and ``bottom`` are exclusive."""

    left: int
    top: int
    right: int
    bottom: int

    @classmethod
    def from_size(cls, left: int, top: int, width: int, height: int) -> Rect:
        return cls(left, top, left + width, top + height)

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    @property
    def area(self) -> int:
        return self.width * self.height

    @property
    def empty(self) -> bool:
        return self.right <= self.left or self.bottom <= self.top

    @property
    def center(self) -> tuple[float, float]:
        return ((self.left + self.right) / 2, (self.top + self.bottom) / 2)

    def intersect(self, other: Rect) -> Rect:
        return Rect(
            max(self.left, other.left),
            max(self.top, other.top),
            min(self.right, other.right),
            min(self.bottom, other.bottom),
        )

    def intersects(self, other: Rect) -> bool:
        return not self.intersect(other).empty

    def contains(self, other: Rect) -> bool:
        return (
            self.left <= other.left
            and self.top <= other.top
            and self.right >= other.right
            and self.bottom >= other.bottom
        )

    def contains_point(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom

    def union(self, other: Rect) -> Rect:
        if self.empty:
            return other
        if other.empty:
            return self
        return Rect(
            min(self.left, other.left),
            min(self.top, other.top),
            max(self.right, other.right),
            max(self.bottom, other.bottom),
        )

    def translate(self, dx: int, dy: int) -> Rect:
        return Rect(self.left + dx, self.top + dy, self.right + dx, self.bottom + dy)

    def relative_to(self, origin: Rect) -> Rect:
        """Express this rect in coordinates local to ``origin``'s top-left corner."""
        return self.translate(-origin.left, -origin.top)

    def distance_squared_to(self, other: Rect) -> float:
        """Squared gap between two rects; zero when they touch or overlap."""
        dx = max(other.left - self.right, self.left - other.right, 0)
        dy = max(other.top - self.bottom, self.top - other.bottom, 0)
        return dx * dx + dy * dy


@dataclass(frozen=True, slots=True)
class Monitor:
    """A connected display, in physical virtual-desktop pixels."""

    id: str  #: stable identifier (device interface path when available)
    device: str  #: GDI device name, e.g. ``\\\\.\\DISPLAY1``; not stable across reboots
    name: str  #: friendly name for display
    bounds: Rect
    work_area: Rect
    dpi: int = BASE_DPI
    primary: bool = False

    @property
    def scale(self) -> float:
        return self.dpi / BASE_DPI

    @property
    def portrait(self) -> bool:
        return self.bounds.height > self.bounds.width

    # -- conversions ----------------------------------------------------------

    def to_local(self, rect: Rect) -> Rect:
        """Virtual-desktop rect -> monitor-local rect (physical pixels)."""
        return rect.relative_to(self.bounds)

    def to_desktop(self, rect: Rect) -> Rect:
        """Monitor-local rect -> virtual-desktop rect (physical pixels)."""
        return rect.translate(self.bounds.left, self.bounds.top)

    def px(self, logical: float) -> int:
        """Length in 96-DPI units -> physical pixels on this monitor."""
        return round(logical * self.scale)

    def point_to_logical(self, x: float, y: float) -> tuple[float, float]:
        """Physical point on this monitor -> Qt global logical point."""
        return (
            self.bounds.left + (x - self.bounds.left) / self.scale,
            self.bounds.top + (y - self.bounds.top) / self.scale,
        )

    def point_to_physical(self, x: float, y: float) -> tuple[float, float]:
        """Qt global logical point on this monitor -> physical point."""
        return (
            self.bounds.left + (x - self.bounds.left) * self.scale,
            self.bounds.top + (y - self.bounds.top) * self.scale,
        )


def virtual_bounds(monitors: Iterable[Monitor]) -> Rect:
    """Bounding box of every monitor."""
    result = Rect(0, 0, 0, 0)
    for monitor in monitors:
        result = result.union(monitor.bounds)
    return result


def largest_overlap(monitors: Iterable[Monitor], rect: Rect) -> Monitor | None:
    """Monitor holding the largest part of ``rect``; the nearest one if none overlaps."""
    candidates = list(monitors)
    if not candidates:
        return None
    best = max(candidates, key=lambda m: m.bounds.intersect(rect).area if m else 0)
    if best.bounds.intersects(rect):
        return best
    return min(candidates, key=lambda m: m.bounds.distance_squared_to(rect))


def spatial_order(monitors: Iterable[Monitor]) -> list[Monitor]:
    """Left-to-right, then top-to-bottom: the order used when cycling monitors."""
    return sorted(monitors, key=lambda m: (m.bounds.center[0], m.bounds.center[1], m.id))
