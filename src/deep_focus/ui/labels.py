"""User-facing names and descriptions, shared by the tray and the settings window."""

from __future__ import annotations

from deep_focus.core.planner import Environment, InputPolicy, Role, Tracking

ENVIRONMENTS = {
    Environment.DEEP: "Deep Focus",
    Environment.SOFT: "Soft Focus",
    Environment.AMBIENT: "Ambient Only",
}
ENVIRONMENT_HINTS = {
    Environment.DEEP: "Dim around your application; other monitors become the animation.",
    Environment.SOFT: "Dim everything else, keeping other monitors faintly visible.",
    Environment.AMBIENT: "Leave this monitor untouched; animate the others.",
}
TRACKING = {Tracking.DYNAMIC: "Dynamic Focus", Tracking.LOCKED: "Locked Focus"}
TRACKING_SHORT = {Tracking.DYNAMIC: "Dynamic", Tracking.LOCKED: "Locked"}
TRACKING_HINTS = {
    Tracking.DYNAMIC: "The spotlight follows whichever window you switch to.",
    Tracking.LOCKED: "The spotlight stays on the window you started with.",
}
INPUT_POLICIES = {
    InputPolicy.PROTECTED: "Protected",
    InputPolicy.PASS_THROUGH: "Pass-through",
}
INPUT_POLICY_HINTS = {
    InputPolicy.PROTECTED: "Clicks on an animation never reach the windows behind it.",
    InputPolicy.PASS_THROUGH: "Clicks go through to the windows behind the animation.",
}
ROLES = {
    Role.FOCUSED: "Focused",
    Role.AMBIENT: "Ambient",
    Role.DIMMED: "Dimmed",
    Role.CLEAR: "Untouched",
    Role.EXCLUDED: "Excluded",
}
HOTKEYS = {
    "toggle": "Toggle focus mode",
    "emergency_exit": "Emergency exit",
    "next_monitor": "Next monitor",
    "previous_monitor": "Previous monitor",
    "next_animation": "Next animation",
    "toggle_lock": "Dynamic / Locked focus",
}
