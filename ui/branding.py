"""Identidade visual: logótipo «pip!», ondas animadas, ícone e mascote."""
from __future__ import annotations

import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap)

from ui import theme


def paint_waves(p: QPainter, rect: QRectF, t: float, color: QColor = None, bars: int = 28):
    """Barras de som animadas (t em segundos)."""
    color = color or QColor(255, 255, 255)
    gap = rect.width() / bars
    bw = gap * 0.55
    for i in range(bars):
        v = 0.5 + 0.5 * math.sin(t * 3.0 + i * 0.55) * math.sin(t * 1.3 + i * 0.21)
        h = rect.height() * (0.18 + 0.82 * abs(v))
        c = QColor(color)
        c.setAlpha(int(110 + 120 * abs(v)))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        x = rect.left() + i * gap + (gap - bw) / 2
        p.drawRoundedRect(QRectF(x, rect.center().y() - h / 2, bw, h), bw / 2, bw / 2)


_ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
_logos: dict[bool, QPixmap | None] = {}


def logo_pixmap(white: bool) -> QPixmap | None:
    """Logótipo «pip!Synthesizer» (versão branca para fundos escuros, a cores para fundos claros)."""
    key = bool(white)
    if key not in _logos:
        pm = QPixmap(os.path.join(_ASSETS, "logo_white.png" if key else "logo_color.png"))
        _logos[key] = None if pm.isNull() else pm
    return _logos[key]


def paint_logo(p: QPainter, rect: QRectF, white: bool | None = None):
    """Logótipo da app, ajustado ao retângulo (mantém a proporção). white=None → conforme o tema (escuro = branco)."""
    pm = logo_pixmap(theme.current().dark if white is None else white)
    if pm is not None:
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        k = min(rect.width() / pm.width(), rect.height() / pm.height())
        w, h = pm.width() * k, pm.height() * k
        p.drawPixmap(QRectF(rect.left() + (rect.width() - w) / 2, rect.top() + (rect.height() - h) / 2, w, h),
                     pm, QRectF(pm.rect()))
        p.restore()
        return
    _paint_bubble(p, rect)


def _paint_bubble(p: QPainter, rect: QRectF):
    """Reserva (se faltar o ficheiro do logótipo): balão arredondado com «pip!»."""
    th = theme.current()
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0, QColor(th.accent))
    g.setColorAt(1, QColor(th.accent2))
    path = QPainterPath()
    r = rect.height() * 0.32
    path.addRoundedRect(rect, r, r)
    tail = QPainterPath()
    tail.moveTo(rect.left() + rect.width() * 0.18, rect.bottom() - 2)
    tail.lineTo(rect.left() + rect.width() * 0.10, rect.bottom() + rect.height() * 0.22)
    tail.lineTo(rect.left() + rect.width() * 0.34, rect.bottom() - 2)
    p.fillPath(path.united(tail), QBrush(g))
    f = QFont("Arial Rounded MT Bold")
    f.setBold(True)
    f.setPixelSize(int(rect.height() * 0.6))
    p.setFont(f)
    p.setPen(QColor("#ffffff"))
    p.drawText(rect, Qt.AlignCenter, "pip!")


def mascot(size: int) -> QPixmap:
    """Retrato de reserva quando o cantor não tem imagem."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    th = theme.current()
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(th.splash[0]))
    g.setColorAt(0.55, QColor(th.splash[1]))
    g.setColorAt(1, QColor(th.splash[2]))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.2, size * 0.2)
    p.fillPath(path, QBrush(g))
    p.setClipPath(path)
    paint_waves(p, QRectF(size * 0.1, size * 0.62, size * 0.8, size * 0.28), 0.8, bars=10)
    p.setClipping(False)
    paint_logo(p, QRectF(size * 0.1, size * 0.2, size * 0.8, size * 0.3), white=True)
    p.end()
    return pm


def placeholder(size: int) -> QPixmap:
    """Retrato neutro (silhueta) para cantores sem imagem. Sem texto nem logótipo."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    th = theme.current()
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(th.splash[0]))
    g.setColorAt(1, QColor(th.splash[2]))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.2, size * 0.2)
    p.fillPath(path, QBrush(g))
    p.setClipPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 150))
    p.drawEllipse(QRectF(size * 0.34, size * 0.18, size * 0.32, size * 0.32))
    p.drawEllipse(QRectF(size * 0.18, size * 0.56, size * 0.64, size * 0.7))
    p.end()
    return pm


def rounded_pixmap(data: bytes | None, w: int, h: int, radius: float = 18.0) -> QPixmap | None:
    """Imagem (bytes) recortada com cantos arredondados; None se não for uma imagem válida."""
    if not data:
        return None
    src = QPixmap()
    if not src.loadFromData(data):
        return None
    src = src.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(path)
    p.drawPixmap((w - src.width()) // 2, (h - src.height()) // 2, src)
    p.end()
    return out


def app_icon() -> QIcon:
    ico = QPixmap(os.path.join(_ASSETS, "icon_256.png"))
    if not ico.isNull():
        return QIcon(ico)
    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_logo(p, QRectF(16, 40, 224, 140))
    p.end()
    return QIcon(pm)
