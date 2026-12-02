"""Frame pacing and adaptive render quality."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

#: Multipliers applied to the render resolution.
LEVELS = (1.0, 0.8, 0.65, 0.5, 0.4)

#: Share of the frame interval the GPU may spend on us before quality is lowered, and the
#: share below which it is worth trying to raise it again. The wide gap prevents flapping.
_LOWER_ABOVE = 0.30
_RAISE_BELOW = 0.10
_LATE_LIMIT = 0.25  #: tolerated fraction of late frames

_LOWER_AFTER = 2.0  #: seconds
_RAISE_AFTER = 15.0


def next_deadline(deadline: float, now: float, interval: float) -> float:
    """When the next frame is due. Frames missed during a stall are skipped, never made up
    for in a burst, and the cadence stays on the same grid."""
    missed = math.floor(max(0.0, now - deadline) / interval)
    return deadline + (missed + 1) * interval


@dataclass
class QualityGovernor:
    """Steps resolution down under sustained load and, slowly, back up."""

    level: int = 0
    _busy: float = field(default=0.0, init=False)
    _calm: float = field(default=0.0, init=False)
    _late: float = field(default=0.0, init=False)

    @property
    def factor(self) -> float:
        return LEVELS[self.level]

    def reset(self) -> None:
        self.level = 0
        self._busy = self._calm = self._late = 0.0

    def update(self, gpu_seconds: float, interval: float, late: bool) -> bool:
        """Record one frame. Returns whether the level changed."""
        self._late += ((1.0 if late else 0.0) - self._late) * 0.05
        load = gpu_seconds / interval if interval > 0 else 0.0
        if load > _LOWER_ABOVE or self._late > _LATE_LIMIT:
            self._busy += interval
            self._calm = 0.0
        elif load < _RAISE_BELOW and self._late < _LATE_LIMIT / 4:
            self._calm += interval
            self._busy = 0.0
        else:
            self._busy = self._calm = 0.0
        if self._busy >= _LOWER_AFTER and self.level < len(LEVELS) - 1:
            self.level += 1
        elif self._calm >= _RAISE_AFTER and self.level > 0:
            self.level -= 1
        else:
            return False
        self._busy = self._calm = 0.0
        return True
