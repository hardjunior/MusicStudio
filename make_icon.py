"""Gera assets/music_studio.ico (multi-tamanho) a partir do ícone desenhado em interface.make_icon()."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtWidgets import QApplication

from interface import make_icon


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841 - necessário para QPixmap
    icon = make_icon()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    pngs = []
    for s in sizes:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        icon.pixmap(s, s).save(buf, "PNG")
        pngs.append((s, bytes(buf.data())))
    out = Path(__file__).with_name("assets") / "music_studio.ico"
    out.parent.mkdir(exist_ok=True)
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for s, data in pngs:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    out.write_bytes(header + entries + blobs)
    print("Criado:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
