"""Widgets reutilizáveis do menu: botão com a textura glitch e linha tracejada.

A textura dos botões grandes vem de `ui/assets/button_texture.png` (glitch verde/branco,
centro branco). Se o ficheiro ainda não existir, o botão sai branco com contorno — igual ao mock.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QPushButton, QWidget

from ui import theme

_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
TEXTURE_FILE = os.path.join(_ASSETS, "button_texture.png")

_texture: QPixmap | None = None
_texture_read = False


def texture_pixmap() -> QPixmap | None:
    """Textura dos botões (guardada em memória); None se o PNG ainda não estiver em assets/."""
    global _texture, _texture_read
    if not _texture_read:
        _texture_read = True
        pm = QPixmap(TEXTURE_FILE)
        _texture = None if pm.isNull() else pm
    return _texture


def texture_missing() -> bool:
    return texture_pixmap() is None


class TextureButton(QPushButton):
    """Botão retangular do menu: textura por trás, texto com contorno preto e preenchimento branco."""

    def __init__(self, text: str = "", parent=None, *, height: int = 92, font_size: int = 17,
                 width: int | None = None):
        super().__init__(text, parent)
        self.setObjectName("texBtn")
        self._font_size = font_size
        self.setFixedHeight(height)
        if width:
            self.setFixedWidth(width)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        pm = texture_pixmap()
        if pm is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(self.rect(), pm)          # estica a textura ao botão (bordo + centro)
        else:                                       # ainda não há textura: retângulo branco
            p.fillRect(r, QColor("#ffffff"))
        if not self.isEnabled():
            p.fillRect(r, QColor(38, 42, 50, 150))
        elif self.isDown():
            p.fillRect(r, QColor(0, 0, 0, 45))
        elif self.underMouse():
            col = QColor(theme.current().accent)
            col.setAlpha(55)
            p.fillRect(r, col)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.current().accent), 2))
            p.drawRect(r.adjusted(1, 1, -2, -2))

        f = QFont(self.font())
        f.setPixelSize(self._font_size)
        f.setBold(True)
        p.setFont(f)
        rect = r.adjusted(16, 6, -16, -6)
        text = self.text()
        if text:
            fm = QFontMetricsF(f)
            tw = fm.horizontalAdvance(text)
            x = rect.x() + max(0.0, (rect.width() - tw) / 2.0)
            y = rect.y() + (rect.height() + fm.ascent() - fm.descent()) / 2.0
            path = QPainterPath()
            path.addText(x, y, f, text)
            pen = QPen(QColor("#141416"))
            pen.setWidthF(max(3.0, self._font_size * 0.24))
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPath(path)                                   # contorno
            p.setPen(Qt.PenStyle.NoPen)
            p.fillPath(path, QColor("#ffffff"))                # preenchimento


class DashedLine(QWidget):
    """Linha tracejada divisória (secções da janela de cantores, como no mock)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(3)
        theme.bus.changed.connect(self.update)

    def paintEvent(self, _):
        p = QPainter(self)
        pen = QPen(QColor(theme.current().border), 3)
        pen.setCapStyle(Qt.FlatCap)
        pen.setDashPattern([9, 7])
        p.setPen(pen)
        y = self.height() / 2.0
        p.drawLine(QPointF(0, y), QPointF(self.width(), y))
