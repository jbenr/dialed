"""Interruptible, time-based value transitions."""

from __future__ import annotations

import math


def ease_in_out(t: float) -> float:
    """Cosine ease-in-out over [0, 1]."""
    t = min(1.0, max(0.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * t)


class Animated:
    """A float that eases towards a target.

    Retargeting mid-flight starts from the value on screen at that moment, so reversing a
    transition never jumps. Time is always passed in, which keeps this deterministic.
    """

    __slots__ = ("_duration", "_from", "_start", "target")

    def __init__(self, value: float = 0.0):
        self._from = value
        self.target = value
        self._start = 0.0
        self._duration = 0.0

    def value(self, now: float) -> float:
        if self._duration <= 0 or now >= self._start + self._duration:
            return self.target
        k = ease_in_out((now - self._start) / self._duration)
        return self._from + (self.target - self._from) * k

    def running(self, now: float) -> bool:
        return self._duration > 0 and now < self._start + self._duration

    def set(self, value: float) -> None:
        """Jump immediately."""
        self._from = self.target = value
        self._duration = 0.0

    def animate_to(self, target: float, now: float, duration: float) -> None:
        if target == self.target and (self.running(now) or self.value(now) == target):
            return  # already there, or already heading there
        current = self.value(now)
        if duration <= 0 or current == target:
            self.set(target)
            return
        self._from, self.target = current, target
        self._start, self._duration = now, duration


#: Opacity treated as fully opaque when splitting it between two layers; below one
#: 8-bit step from black, so the difference is invisible.
_MAX_SPLIT = 1.0 - 1.0 / 255.0


def split_dim(dim: float, front_share: float) -> tuple[float, float]:
    """Split one dim level across two stacked layers, returning ``(front, back)``.

    Stacked opacities multiply their transmission, so the split is done in log space:
    wherever both layers cover the desktop the result is exactly ``dim`` for any share.
    This lets the spotlight cross-fade between windows with a rock-steady background.
    """
    dim = min(1.0, max(0.0, dim))
    share = min(1.0, max(0.0, front_share))
    if share >= 1.0:
        return dim, 0.0
    if share <= 0.0:
        return 0.0, dim
    transmission = 1.0 - min(dim, _MAX_SPLIT)
    return 1.0 - transmission**share, 1.0 - transmission ** (1.0 - share)
