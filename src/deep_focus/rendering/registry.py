"""Discovery of animations.

Every ``*.frag`` file in the shaders folder is an animation. Its header comments describe
it, so dropping a file in place is all it takes for it to appear in the settings and tray:

    // @name Deep Space
    // @order 10
    // @backdrop 0.25

Files in ``%LOCALAPPDATA%\\DeepFocus\\shaders`` are picked up the same way.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from deep_focus.config.models import PURE_BLACK
from deep_focus.config.storage import data_dir

log = logging.getLogger(__name__)

SHADER_DIR = Path(__file__).with_name("shaders")
DEFAULT_ANIMATION = "deep_space"

_TAG = re.compile(r"^\s*//\s*@(\w+)\s+(.+?)\s*$", re.MULTILINE)
_ID = re.compile(r"^[a-z0-9_]+$")


@dataclass(frozen=True, slots=True)
class Animation:
    id: str
    name: str
    source: str | None  #: ``None`` for Pure Black, which is never rendered
    order: int = 500
    scale: float = 1.0  #: multiplies the user's resolution scale
    backdrop: float | None = None  #: scale of an optional low-resolution first pass
    backdrop_every: int = 1  #: frames between updates of that pass

    @property
    def is_black(self) -> bool:
        return self.source is None


BLACK = Animation(PURE_BLACK, "Pure Black", None, order=1000)


def parse(identifier: str, source: str) -> Animation:
    """Read an animation's metadata. Raises ValueError if it is unusable."""
    if not _ID.match(identifier):
        raise ValueError("file name may only contain lowercase letters, digits and _")
    if "vec3 scene(" not in source:
        raise ValueError("missing 'vec3 scene(vec2 p)'")
    tags = dict(_TAG.findall(source))
    backdrop = float(tags["backdrop"]) if "backdrop" in tags else None
    scale = float(tags.get("scale", 1.0))
    for value in (backdrop, scale):
        if value is not None and not 0.05 <= value <= 1.0:
            raise ValueError("@scale and @backdrop must be between 0.05 and 1")
    every = int(tags.get("backdrop_every", 1))
    if not 1 <= every <= 8:
        raise ValueError("@backdrop_every must be between 1 and 8")
    if backdrop is not None and "vec4 backdrop(" not in source:
        raise ValueError("@backdrop declared without 'vec4 backdrop(vec2 p)'")
    return Animation(
        id=identifier,
        name=tags.get("name") or identifier.replace("_", " ").title(),
        source=source,
        order=int(tags.get("order", 500)),
        scale=scale,
        backdrop=backdrop,
        backdrop_every=every,
    )


class Registry:
    def __init__(self, animations: Iterable[Animation]):
        unique = {a.id: a for a in animations}
        unique[BLACK.id] = BLACK
        self.animations = tuple(sorted(unique.values(), key=lambda a: (a.order, a.name)))
        self._by_id = unique

    @classmethod
    def discover(cls, folders: Iterable[Path] | None = None) -> Registry:
        found = []
        for folder in folders or (SHADER_DIR, data_dir() / "shaders"):
            for path in sorted(folder.glob("*.frag")):
                try:
                    found.append(parse(path.stem, path.read_text(encoding="utf-8")))
                except (OSError, ValueError) as exc:
                    log.warning("Ignoring animation %s: %s", path.name, exc)
        return cls(found)

    def get(self, animation_id: str | None) -> Animation:
        """The animation, the default if unknown, or black if even that is missing."""
        return self._by_id.get(self.resolve(animation_id), BLACK)

    def resolve(self, animation_id: str | None) -> str:
        if animation_id in self._by_id:
            return animation_id
        return DEFAULT_ANIMATION if DEFAULT_ANIMATION in self._by_id else BLACK.id

    def after(self, animation_id: str) -> str:
        """Next animation in display order, wrapping around."""
        ids = [a.id for a in self.animations]
        return ids[(ids.index(self.resolve(animation_id)) + 1) % len(ids)]
