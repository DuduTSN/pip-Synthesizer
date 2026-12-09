"""Splash screen animada de pip!Synthesizer."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath,
                           QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QWidget

from core.i18n import tr
from ui import branding, theme

VERSION = "1.01"


def _hexagon(cx: float, cy: float, r: float, rot: float) -> QPolygonF:
    return QPolygonF([QPointF(cx + r * math.cos(rot + k * math.pi / 3), cy + r * math.sin(rot + k * math.pi / 3))
                      for k in range(6)])


def _shade(c: QColor, k: float) -> QColor:
    """k < 1 escurece, k > 1 aclara (misturando com branco)."""
    if k <= 1:
        return QColor(int(c.red() * k), int(c.green() * k), int(c.blue() * k))
    t = min(1.0, k - 1)
    return QColor(int(c.red() + (255 - c.red()) * t), int(c.green() + (255 - c.green()) * t),
                  int(c.blue() + (255 - c.blue()) * t))


class Splash(QWidget):
    """Splash: fundo azul com hexágonos a flutuar (bokeh), logótipo ao centro e crédito no canto."""
    W, H = 660, 440

    def __init__(self):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(self.W, self.H)
        self._t = 0.0
        self._progress = 0.0
        self._target = 0.0
        self._text = tr("A iniciar…")
        self._anim = None
        rnd = random.Random(11)
        # (x, y, raio, velocidade, fase, tipo): 0 = claro/brilhante, 1 = azul médio, 2 = cinzento escuro
        self._hex = [(rnd.random(), rnd.random(), rnd.uniform(4.0, 15.0), rnd.uniform(0.006, 0.02),
                      rnd.uniform(0, 6.28), rnd.choices((0, 1, 2), (5, 4, 2))[0]) for _ in range(78)]
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)
        scr = QGuiApplication.primaryScreen()
        if scr:
            c = scr.availableGeometry().center()
            self.move(c.x() - self.W // 2, c.y() - self.H // 2)

    def set_progress(self, value: float, text: str):
        self._target = max(0.0, min(1.0, value))
        self._text = text
        self.update()

    def _tick(self):
        self._t += 0.033
        self._progress += (self._target - self._progress) * 0.18
        self.update()

    def fade_out(self, ms: int = 300):
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(ms)
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)
        self._anim.finished.connect(self.close)
        self._anim.start()

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(8, 8, self.W - 16, self.H - 16)
        for i in range(6):  # sombra suave
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 4), 26 + i, 26 + i)
        path = QPainterPath()
        path.addRoundedRect(r, 26, 26)
        c0, c1, c2 = (QColor(x) for x in th.splash)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, _shade(c0, 0.62))
        g.setColorAt(0.5, _shade(c1, 0.72))
        g.setColorAt(1.0, _shade(c0, 0.55))
        p.fillPath(path, QBrush(g))
        p.setClipPath(path)
        # raios de luz diagonais, muito suaves
        for x0, w, a in ((0.18, 0.10, 20), (0.46, 0.16, 16), (0.74, 0.08, 22)):
            ray = QPainterPath()
            ray.moveTo(r.left() + r.width() * x0, r.top())
            ray.lineTo(r.left() + r.width() * (x0 + w), r.top())
            ray.lineTo(r.left() + r.width() * (x0 + w - 0.22), r.bottom())
            ray.lineTo(r.left() + r.width() * (x0 - 0.22), r.bottom())
            p.fillPath(ray, QColor(255, 255, 255, a))
        # faixa de luz atrás do logótipo (dá contraste ao texto escuro)
        cy = r.top() + r.height() * 0.50
        band = QLinearGradient(0, cy - 70, 0, cy + 70)
        light = _shade(c2, 1.55)
        for pos, a in ((0.0, 0), (0.5, 150), (1.0, 0)):
            col = QColor(light)
            col.setAlpha(a)
            band.setColorAt(pos, col)
        p.fillRect(QRectF(r.left(), cy - 70, r.width(), 140), QBrush(band))
        # hexágonos a flutuar
        for x, y, rad, spd, ph, kind in self._hex:
            px = r.left() + ((x + 0.015 * math.sin(self._t * 0.5 + ph)) % 1.0) * r.width()
            py = r.top() + ((y - self._t * spd) % 1.0) * r.height()
            tw = 0.65 + 0.35 * math.sin(self._t * 1.6 + ph)
            if kind == 0:
                base = QColor(205, 228, 255)
                glow = QRadialGradient(px, py, rad * 2.6)
                gc = QColor(190, 220, 255, int(70 * tw))
                glow.setColorAt(0, gc)
                gc2 = QColor(gc)
                gc2.setAlpha(0)
                glow.setColorAt(1, gc2)
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(glow))
                p.drawEllipse(QPointF(px, py), rad * 2.6, rad * 2.6)
                alpha = int(215 * tw)
            elif kind == 1:
                base, alpha = QColor(110, 160, 225), int(170 * tw)
            else:
                base, alpha = QColor(40, 46, 58), int(150 * tw)
            col = QColor(base)
            col.setAlpha(alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPolygon(_hexagon(px, py, rad, ph))
            facet = QColor(_shade(base, 1.45))      # faceta mais clara, como nos hexágonos da referência
            facet.setAlpha(int(alpha * 0.8))
            p.setBrush(facet)
            p.drawPolygon(_hexagon(px - rad * 0.12, py - rad * 0.12, rad * 0.55, ph))
        # logótipo (a cores) ao centro
        branding.paint_logo(p, QRectF(r.left() + r.width() * 0.06, cy - 62, r.width() * 0.88, 124), white=False)
        # crédito
        f = QFont()
        f.setPixelSize(15)
        f.setBold(True)
        f.setItalic(True)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 235))
        p.drawText(QRectF(r.left() + 20, r.bottom() - 40, r.width() * 0.62, 24),
                   Qt.AlignLeft | Qt.AlignVCenter, "by Dudu (UniverStars, BETWEEN WORLDS)")
        # progresso (fino, na base) + estado
        bar = QRectF(r.left() + 20, r.bottom() - 12, r.width() - 40, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 60))
        p.drawRoundedRect(bar, 1.5, 1.5)
        p.setBrush(QColor(255, 255, 255, 230))
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(6.0, bar.width() * self._progress), 3), 1.5, 1.5)
        f2 = QFont()
        f2.setPixelSize(12)
        p.setFont(f2)
        p.setPen(QColor(255, 255, 255, 220))
        p.drawText(QRectF(r.left() + 20, r.bottom() - 40, r.width() - 40, 24),
                   Qt.AlignRight | Qt.AlignVCenter, f"{self._text} • v{VERSION}")
