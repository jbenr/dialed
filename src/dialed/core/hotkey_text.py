"""Parsing and formatting of hotkey strings such as ``Ctrl+Alt+Right``."""

from __future__ import annotations

from dataclasses import dataclass

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "meta": MOD_WIN,
    "super": MOD_WIN,
}
_MODIFIER_ORDER = (
    (MOD_CONTROL, "Ctrl"),
    (MOD_ALT, "Alt"),
    (MOD_SHIFT, "Shift"),
    (MOD_WIN, "Win"),
)

_KEYS: dict[str, int] = {
    "Backspace": 0x08, "Tab": 0x09, "Enter": 0x0D, "Pause": 0x13, "Escape": 0x1B,
    "Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24,
    "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D, "Delete": 0x2E,
    "Num*": 0x6A, "Num+": 0x6B, "Num-": 0x6D, "Num.": 0x6E, "Num/": 0x6F,
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0,
    "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
}  # fmt: skip
_KEYS.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
_KEYS.update({chr(c): c for c in range(ord("0"), ord("9") + 1)})
_KEYS.update({f"F{n}": 0x6F + n for n in range(1, 25)})
_KEYS.update({f"Num{n}": 0x60 + n for n in range(10)})

_ALIASES = {"esc": "escape", "return": "enter", "del": "delete", "ins": "insert",
            "pgup": "pageup", "pgdn": "pagedown", "plus": "="}  # fmt: skip
_LOOKUP = {name.lower(): (name, code) for name, code in _KEYS.items()}
_NAMES = {code: name for name, code in _KEYS.items()}


class HotkeyError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Hotkey:
    modifiers: int
    key: int

    def __str__(self) -> str:
        parts = [label for bit, label in _MODIFIER_ORDER if self.modifiers & bit]
        return "+".join([*parts, _NAMES[self.key]])


def parse(text: str) -> Hotkey:
    """Parse a hotkey, rejecting combinations that would hijack ordinary typing."""
    tokens = _split(text)
    if not tokens:
        raise HotkeyError("the shortcut is empty")
    modifiers = 0
    key: int | None = None
    for token in tokens:
        lowered = token.lower()
        if lowered in _MODIFIERS:
            modifiers |= _MODIFIERS[lowered]
            continue
        entry = _LOOKUP.get(_ALIASES.get(lowered, lowered))
        if entry is None:
            raise HotkeyError(f"unknown key “{token}”")
        if key is not None:
            raise HotkeyError("use exactly one key besides the modifiers")
        key = entry[1]
    if key is None:
        raise HotkeyError("add a key to the modifiers")
    function_key = 0x70 <= key <= 0x87
    if not modifiers & ~MOD_SHIFT and not function_key:
        raise HotkeyError("include Ctrl, Alt or Win")
    return Hotkey(modifiers, key)


def _split(text: str) -> list[str]:
    """Split on '+', keeping names that contain one (``Num+``)."""
    tokens: list[str] = []
    for part in text.split("+"):
        part = part.strip()
        if part:
            tokens.append(part)
        elif tokens and tokens[-1].lower() == "num":
            tokens[-1] = "Num+"
    return tokens


def key_name(virtual_key: int) -> str | None:
    return _NAMES.get(virtual_key)
