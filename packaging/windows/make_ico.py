"""Render assets/icon.svg to a Windows .ico: python make_ico.py <output.ico>."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
source = Path(__file__).resolve().parents[2] / "assets" / "icon.svg"
image = QImage(256, 256, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
painter = QPainter(image)
QSvgRenderer(str(source)).render(painter)
painter.end()
output = Path(sys.argv[1])
output.parent.mkdir(parents=True, exist_ok=True)
if not image.save(str(output), "ICO"):
    sys.exit(f"Could not write {output}")
