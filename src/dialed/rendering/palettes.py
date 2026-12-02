"""Colour palettes shared by every animation.

A palette is five colours, from the void to the brightest highlight. They are written as
ordinary sRGB hex values and handed to shaders in linear light.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    id: str
    name: str
    colors: tuple[str, str, str, str, str]  #: void, shadow, body, accent, highlight

    @property
    def linear(self) -> tuple[float, ...]:
        """Fifteen linear-light components, ready for a ``vec3[5]`` uniform."""
        return tuple(_to_linear(int(c[i : i + 2], 16)) for c in self.colors for i in (1, 3, 5))


def _to_linear(value: int) -> float:
    v = value / 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


_ALL = (
    Palette("midnight", "Midnight", ("#020308", "#0b1638", "#26306f", "#584a8e", "#ccd6ff")),
    Palette("abyss", "Abyss", ("#010507", "#06222b", "#0f4a56", "#2f7480", "#c6ecf0")),
    Palette("dusk", "Dusk", ("#050307", "#22122e", "#54285c", "#8c5470", "#f2d9de")),
    Palette("ember", "Ember", ("#060302", "#26120c", "#573019", "#8f6136", "#f6e3c8")),
    Palette("moss", "Moss", ("#020503", "#0d2119", "#22463a", "#557a62", "#d9ecdc")),
    Palette("graphite", "Graphite", ("#030304", "#14151a", "#33363f", "#656a77", "#dfe2ea")),
)

PALETTES: dict[str, Palette] = {p.id: p for p in _ALL}
DEFAULT_PALETTE = "midnight"


def get(palette_id: str) -> Palette:
    return PALETTES.get(palette_id, PALETTES[DEFAULT_PALETTE])
