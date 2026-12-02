"""Uniform values and the scene coordinate system.

Shaders work in *scene units*: one unit is 1080 physical pixels, y points up. In
continuous mode the origin is the centre of the virtual desktop, so neighbouring monitors
show adjoining parts of one scene whatever their resolution or DPI. In independent mode
every monitor is centred on itself and gets its own seed.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass

from deep_focus.geometry import Rect

UNIT = 1080.0


@dataclass(frozen=True, slots=True)
class View:
    """The part of the scene a monitor looks at."""

    origin: tuple[float, float]  #: scene coordinates of the bottom-left corner
    extent: tuple[float, float]  #: size in scene units
    position: tuple[float, float]  #: pixels from the virtual desktop's top-left
    size: tuple[float, float]  #: pixels
    virtual: tuple[float, float]  #: virtual desktop size in pixels
    seed: float


def view_for(bounds: Rect, virtual: Rect, key: str, continuous: bool) -> View:
    if continuous:
        cx, cy = virtual.center
        seed = 1.0
    else:
        cx, cy = bounds.center
        seed = float(zlib.crc32(key.encode()) % 4093 + 2)
    return View(
        origin=((bounds.left - cx) / UNIT, (cy - bounds.bottom) / UNIT),
        extent=(bounds.width / UNIT, bounds.height / UNIT),
        position=(bounds.left - virtual.left, bounds.top - virtual.top),
        size=(bounds.width, bounds.height),
        virtual=(virtual.width, virtual.height),
        seed=seed,
    )


@dataclass(slots=True)
class Look:
    """Animated appearance values, eased towards their targets between frames."""

    speed: float = 0.35
    brightness: float = 0.25
    intensity: float = 0.40
    palette: tuple[float, ...] = (0.0,) * 15

    def approach(self, target: Look, amount: float) -> bool:
        """Move towards ``target``. Returns whether a visible difference remains."""
        remaining = False
        for name in ("speed", "brightness", "intensity"):
            current, goal = getattr(self, name), getattr(target, name)
            if abs(goal - current) < 5e-4:
                setattr(self, name, goal)
            else:
                setattr(self, name, current + (goal - current) * amount)
                remaining = True
        if self.palette != target.palette:
            if all(abs(a - b) < 2e-4 for a, b in zip(self.palette, target.palette, strict=True)):
                self.palette = target.palette
            else:
                self.palette = tuple(
                    a + (b - a) * amount for a, b in zip(self.palette, target.palette, strict=True)
                )
                remaining = True
        return remaining
