"""Process DPI awareness."""

from __future__ import annotations

import logging

from deep_focus.platform.windows import api

log = logging.getLogger(__name__)


def enable_per_monitor_v2() -> bool:
    """Opt into Per-Monitor-V2. Must run before any window (or QApplication) exists."""
    context = api.DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
    if api.SetProcessDpiAwarenessContext(context):
        return True
    # Fails with "access denied" when a manifest already set it, which is fine.
    active = bool(api.AreDpiAwarenessContextsEqual(api.GetThreadDpiAwarenessContext(), context))
    if not active:
        log.error("Per-Monitor-V2 DPI awareness is unavailable; overlays may be misplaced")
    return active
