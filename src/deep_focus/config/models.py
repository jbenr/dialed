"""Typed configuration model.

Every field declares its default and its valid range. Loading is tolerant by design: an
unknown key is ignored, and an invalid value falls back to that field's default while the
rest of the file is kept. A broken config must never prevent the app from starting.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, is_dataclass
from enum import Enum
from typing import Any, get_type_hints

from deep_focus.core.planner import Environment, InputPolicy, Tracking

CONFIG_VERSION = 1

FPS_CHOICES = (15, 24, 30, 60)
PURE_BLACK = "pure_black"


def _number(default: float, low: float, high: float):
    return field(default=default, metadata={"min": low, "max": high})


def _choice(default, choices):
    return field(default=default, metadata={"choices": tuple(choices)})


@dataclass
class GeneralConfig:
    launch_at_startup: bool = False
    start_minimized: bool = True


@dataclass
class FocusConfig:
    environment: Environment = Environment.DEEP
    tracking: Tracking = Tracking.DYNAMIC
    background_opacity: float = _number(0.85, 0.0, 1.0)
    inactive_monitor_opacity: float = _number(0.75, 0.0, 1.0)
    transition_ms: int = _number(800, 0, 3000)
    ambient_input_policy: InputPolicy = InputPolicy.PROTECTED


@dataclass
class AnimationConfig:
    name: str = "deep_space"
    speed: float = _number(0.35, 0.0, 2.0)
    brightness: float = _number(0.25, 0.02, 1.0)
    intensity: float = _number(0.40, 0.0, 1.0)
    palette: str = "midnight"
    continuous: bool = True


@dataclass
class PerformanceConfig:
    target_fps: int = _choice(30, FPS_CHOICES)
    resolution_scale: float = _number(0.75, 0.25, 1.0)
    adaptive_quality: bool = True
    battery_saver: bool = True
    pause_on_lock: bool = True


@dataclass
class HotkeyConfig:
    toggle: str = "Ctrl+Alt+F"
    emergency_exit: str = "Ctrl+Alt+Escape"
    next_monitor: str = "Ctrl+Alt+Right"
    previous_monitor: str = "Ctrl+Alt+Left"
    next_animation: str = "Ctrl+Alt+A"
    toggle_lock: str = "Ctrl+Alt+L"


@dataclass
class MonitorOverride:
    """Per-monitor deviations from the global animation; ``None`` means inherit."""

    animation: str | None = None
    brightness: float | None = None


@dataclass
class MonitorsConfig:
    excluded: list[str] = field(default_factory=list)
    overrides: dict[str, MonitorOverride] = field(default_factory=dict)


@dataclass
class Config:
    config_version: int = CONFIG_VERSION
    general: GeneralConfig = field(default_factory=GeneralConfig)
    focus: FocusConfig = field(default_factory=FocusConfig)
    animation: AnimationConfig = field(default_factory=AnimationConfig)
    performance: PerformanceConfig = field(default_factory=PerformanceConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    monitors: MonitorsConfig = field(default_factory=MonitorsConfig)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self, dict_factory=_plain)

    @classmethod
    def from_dict(cls, data: Any) -> tuple[Config, list[str]]:
        """Build a config from untrusted data. Returns it with a list of problems."""
        problems: list[str] = []
        if not isinstance(data, dict):
            return cls(), ["configuration root is not an object"]
        data = migrate(data)
        config = cls()
        for f in fields(config):
            section = getattr(config, f.name)
            if not is_dataclass(section):
                continue
            raw = data.get(f.name, {})
            if not isinstance(raw, dict):
                problems.append(f"{f.name}: expected an object")
            elif isinstance(section, MonitorsConfig):
                _load_monitors(section, raw, problems)
            else:
                _load_section(section, raw, f.name, problems)
        return config, problems


def migrate(data: dict[str, Any]) -> dict[str, Any]:
    """Upgrade older schemas in place. Version 1 is the first, so nothing to do yet."""
    data = dict(data)
    data["config_version"] = CONFIG_VERSION
    return data


def _plain(items):
    return {key: value.value if isinstance(value, Enum) else value for key, value in items}


def bounds(section: type, name: str) -> tuple[float, float]:
    """Declared (min, max) of a numeric field, for building UI controls."""
    for f in fields(section):
        if f.name == name:
            return f.metadata["min"], f.metadata["max"]
    raise KeyError(name)


def _coerce(value: Any, kind: Any, metadata: Any) -> Any:
    """Return ``value`` as ``kind`` or raise ValueError."""
    if isinstance(kind, type) and issubclass(kind, Enum):
        return kind(value)
    if kind is bool:
        if not isinstance(value, bool):
            raise ValueError("expected true or false")
        return value
    if kind in (int, float):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("expected a number")
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("not a finite number")
        if "choices" in metadata:
            if value not in metadata["choices"]:
                raise ValueError(f"expected one of {metadata['choices']}")
        elif "min" in metadata:
            value = min(metadata["max"], max(metadata["min"], value))
        return kind(value)
    if kind is str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("expected text")
        return value
    raise ValueError(f"unsupported type {kind}")


def _load_section(section: Any, raw: dict, path: str, problems: list[str]) -> None:
    hints = get_type_hints(type(section))
    for f in fields(section):
        if f.name not in raw:
            continue
        try:
            setattr(section, f.name, _coerce(raw[f.name], hints[f.name], f.metadata))
        except (ValueError, TypeError) as exc:
            problems.append(f"{path}.{f.name}: {exc}")


def _load_monitors(section: MonitorsConfig, raw: dict, problems: list[str]) -> None:
    excluded = raw.get("excluded", [])
    if isinstance(excluded, list) and all(isinstance(x, str) for x in excluded):
        section.excluded = list(dict.fromkeys(excluded))
    else:
        problems.append("monitors.excluded: expected a list of identifiers")
    overrides = raw.get("overrides", {})
    if not isinstance(overrides, dict):
        problems.append("monitors.overrides: expected an object")
        return
    low, high = bounds(AnimationConfig, "brightness")
    for monitor_id, values in overrides.items():
        if not isinstance(values, dict):
            problems.append(f"monitors.overrides[{monitor_id}]: expected an object")
            continue
        entry = MonitorOverride()
        if isinstance(values.get("animation"), str):
            entry.animation = values["animation"]
        brightness = values.get("brightness")
        if isinstance(brightness, int | float) and not isinstance(brightness, bool):
            entry.brightness = min(high, max(low, float(brightness)))
        if entry != MonitorOverride():
            section.overrides[monitor_id] = entry
