"""Render still frames of animations to PNG, for design work and documentation.

python scripts/render_still.py deep_space out.png --size 1920x1080 --time 100
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtGui import QImage

from deep_focus.geometry import Rect
from deep_focus.rendering.offscreen import OffscreenRenderer
from deep_focus.rendering.registry import Registry


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("animation")
    parser.add_argument("output", type=Path)
    parser.add_argument("--size", default="1920x1080")
    parser.add_argument("--time", type=float, default=100.0)
    parser.add_argument("--palette", default="midnight")
    parser.add_argument("--brightness", type=float, default=0.25)
    parser.add_argument("--intensity", type=float, default=0.40)
    parser.add_argument("--scale", type=float, default=0.75)
    parser.add_argument("--origin", default="0,0", help="left,top, to look at another region")
    args = parser.parse_args()

    width, height = (int(v) for v in args.size.split("x"))
    left, top = (int(v) for v in args.origin.split(","))
    renderer = OffscreenRenderer()
    try:
        pixels = renderer.render(
            Registry.discover().get(args.animation),
            Rect.from_size(left, top, width, height),
            virtual=Rect.from_size(0, 0, width, height),
            time=args.time,
            palette=args.palette,
            brightness=args.brightness,
            intensity=args.intensity,
            scale=args.scale,
        )
    finally:
        renderer.close()
    image = QImage(pixels, width, height, width * 4, QImage.Format.Format_RGBA8888)
    if not image.convertToFormat(QImage.Format.Format_RGB888).save(str(args.output)):
        print(f"could not write {args.output}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
