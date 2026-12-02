"""Focus-mode lifecycle state machine."""

from __future__ import annotations

from collections.abc import Callable
from enum import Enum


class FocusState(Enum):
    DISABLED = "disabled"
    ENTERING = "entering"
    ACTIVE = "active"
    EXITING = "exiting"
    ERROR = "error"


#: ENTERING<->EXITING are allowed so a toggle mid-transition simply reverses it.
#: Every state may drop to ERROR, and ERROR may only be cleared to DISABLED.
_ALLOWED: dict[FocusState, frozenset[FocusState]] = {
    FocusState.DISABLED: frozenset({FocusState.ENTERING, FocusState.ERROR}),
    FocusState.ENTERING: frozenset(
        {FocusState.ACTIVE, FocusState.EXITING, FocusState.DISABLED, FocusState.ERROR}
    ),
    FocusState.ACTIVE: frozenset({FocusState.EXITING, FocusState.DISABLED, FocusState.ERROR}),
    FocusState.EXITING: frozenset({FocusState.DISABLED, FocusState.ENTERING, FocusState.ERROR}),
    FocusState.ERROR: frozenset({FocusState.DISABLED}),
}


class InvalidTransition(RuntimeError):
    pass


class StateMachine:
    def __init__(self, on_change: Callable[[FocusState, FocusState], None] | None = None):
        self._state = FocusState.DISABLED
        self._on_change = on_change

    @property
    def state(self) -> FocusState:
        return self._state

    @property
    def engaged(self) -> bool:
        """Focus mode is on, or on its way on."""
        return self._state in (FocusState.ENTERING, FocusState.ACTIVE)

    @property
    def overlays_visible(self) -> bool:
        return self._state in (FocusState.ENTERING, FocusState.ACTIVE, FocusState.EXITING)

    def can(self, target: FocusState) -> bool:
        return target in _ALLOWED[self._state]

    def to(self, target: FocusState) -> None:
        if target is self._state:
            return
        if not self.can(target):
            raise InvalidTransition(f"{self._state.value} -> {target.value}")
        previous, self._state = self._state, target
        if self._on_change:
            self._on_change(previous, target)
