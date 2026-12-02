"""Pure focus-mode decisions: which monitor does what, and where the spotlight opens.

Nothing here touches Win32 or Qt, so every rule can be unit-tested directly.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

from deep_focus.geometry import Monitor, Rect, largest_overlap, spatial_order


class Environment(str, Enum):
    DEEP = "deep"
    SOFT = "soft"
    AMBIENT = "ambient"


class Tracking(str, Enum):
    DYNAMIC = "dynamic"
    LOCKED = "locked"


class InputPolicy(str, Enum):
    PROTECTED = "protected"
    PASS_THROUGH = "pass_through"


class Role(Enum):
    FOCUSED = "focused"  #: dimmed around the focused application
    AMBIENT = "ambient"  #: covered by the ambient animation
    DIMMED = "dimmed"  #: dimmed, original contents still visible
    CLEAR = "clear"  #: active monitor left untouched (Ambient Only)
    EXCLUDED = "excluded"  #: opted out of focus mode entirely


@dataclass(frozen=True, slots=True)
class Opening:
    """A hole in a dim overlay, in monitor-local physical pixels.

    Openings are applied in order, bottom window first. One with ``lit=False`` closes what
    earlier ones opened: a window lying in front of the spotlight.
    """

    rect: Rect
    radius: int = 0
    lit: bool = True


@dataclass(frozen=True, slots=True)
class LitWindow:
    """A window that should stay bright (or, unlit, dark), in virtual-desktop pixels."""

    bounds: Rect
    rounded: bool = False
    lit: bool = True


#: Windows 11 corner radius in 96-DPI units. One less than the real 8 so that the cut
#: never bites into the application's own pixels.
CORNER_RADIUS = 7


def assign_roles(
    monitors: Iterable[Monitor],
    active_id: str | None,
    environment: Environment,
    excluded: Collection[str] = (),
) -> dict[str, Role]:
    roles: dict[str, Role] = {}
    for monitor in monitors:
        if monitor.id in excluded:
            roles[monitor.id] = Role.EXCLUDED
        elif monitor.id == active_id:
            roles[monitor.id] = Role.CLEAR if environment is Environment.AMBIENT else Role.FOCUSED
        else:
            roles[monitor.id] = Role.DIMMED if environment is Environment.SOFT else Role.AMBIENT
    return roles


def cycle_monitor(
    monitors: Iterable[Monitor],
    active_id: str | None,
    step: int,
    excluded: Collection[str] = (),
) -> Monitor | None:
    """Next non-excluded monitor in spatial order, wrapping around."""
    order = [m for m in spatial_order(monitors) if m.id not in excluded]
    if not order:
        return None
    ids = [m.id for m in order]
    if active_id not in ids:
        return order[0] if step > 0 else order[-1]
    return order[(ids.index(active_id) + step) % len(order)]


#: Another monitor must hold this much more of a window before it takes over, so a window
#: resting across a bezel does not make the active monitor flip back and forth.
_FOLLOW_HYSTERESIS = 1.15


def follow_monitor(
    monitors: Sequence[Monitor],
    active_id: str | None,
    bounds: Rect | None,
    excluded: Collection[str] = (),
) -> Monitor | None:
    """Monitor that should become active because the window moved there, if any."""
    if bounds is None or bounds.empty:
        return None
    best = largest_overlap(monitors, bounds)
    if best is None or best.id == active_id or best.id in excluded:
        return None
    current = next((m for m in monitors if m.id == active_id), None)
    if current is not None:
        held = current.bounds.intersect(bounds).area
        if best.bounds.intersect(bounds).area <= held * _FOLLOW_HYSTERESIS:
            return None
    return best


def openings_for(monitor: Monitor, windows: Sequence[LitWindow]) -> tuple[Opening, ...]:
    """Clip lit windows to a monitor. Windows elsewhere produce nothing."""
    result = []
    for window in windows:
        clipped = window.bounds.intersect(monitor.bounds)
        if clipped.empty:
            continue
        # A window cut off by the monitor edge has no rounded corner there; a square
        # opening may reveal a few background pixels but never hides the application.
        rounded = window.rounded and clipped == window.bounds
        radius = monitor.px(CORNER_RADIUS) if rounded else 0
        result.append(Opening(monitor.to_local(clipped), radius, window.lit))
    return tuple(result)
