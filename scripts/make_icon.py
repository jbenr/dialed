"""Write the application icon (an .ico with PNG frames) used by the packaged executable."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap  # noqa: E402

from deep_focus.ui.icons import app_icon  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def frame(size: int) -> bytes:
    """The eclipse on a near-black disc, so it also reads on light backgrounds."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(9, 10, 16))
    painter.setPen(QColor(0, 0, 0, 0))
    painter.drawEllipse(0, 0, size, size)
    painter.drawPixmap(0, 0, app_icon(True).pixmap(size, size))
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    QGuiApplication([])
    frames = [frame(size) for size in SIZES]
    offset = 6 + 16 * len(frames)
    header = struct.pack("<HHH", 0, 1, len(frames))
    for size, data in zip(SIZES, frames, strict=True):
        edge = size % 256  # 256 is stored as 0
        header += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    target = ROOT / "src" / "deep_focus" / "resources" / "icons" / "deep_focus.ico"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(header + b"".join(frames))
    print(target)


if __name__ == "__main__":
    main()
