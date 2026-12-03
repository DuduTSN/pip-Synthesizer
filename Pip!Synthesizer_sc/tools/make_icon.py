"""Gera icon.ico (ícone do .exe) a partir do logótipo desenhado em ui/branding.py."""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap  # noqa: E402

from ui import branding  # noqa: E402


def main():
    app = QGuiApplication(sys.argv)  # noqa: F841
    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    branding.paint_logo(p, QRectF(16, 40, 224, 140))
    p.end()
    out = os.path.join(ROOT, "icon.ico")
    if pm.save(out, "ICO"):
        print("Ícone criado:", os.path.abspath(out))
    else:
        print("Não foi possível criar o ícone (o .exe fica com o ícone padrão).")


if __name__ == "__main__":
    main()
