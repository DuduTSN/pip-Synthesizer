"""Barra de pitch por baixo do piano roll: desenha-se a curva de afinação (cêntimos) da faixa atual.

Botão esquerdo: pincel (desenha) • botão direito: borracha • «Limpar»: apaga a curva da faixa.
O eixo horizontal acompanha o piano roll (zoom e scroll).
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QWidget

from core import pitchcurve as pc
from core.i18n import tr
from ui import theme
from ui.metrics import PIANO_KEY_W as KEY_W

RANGE = 300.0   # cêntimos visíveis acima/abaixo do centro (±3 semitons)


class PitchLane(QWidget):
    def __init__(self, roll, parent=None):
        super().__init__(parent)
        self.roll = roll
        self.setMinimumHeight(70)
        self.setMouseTracking(True)
        self._last = None
        self._erasing = False
        self.btn = QPushButton(tr("Limpar"), self)
        self.btn.setFixedWidth(70)
        self.btn.clicked.connect(self.clear)
        roll.viewChanged.connect(self.update)
        roll.changed.connect(self.update)
        theme.bus.changed.connect(self.update)

    # ------------------------------------------------------------ dados
    def points(self) -> list:
        return self.roll.track.pitch

    def clear(self):
        if self.points():
            self.roll._push_undo()
            self.points().clear()
            self.roll.changed.emit()
            self.update()

    def _to_data(self, pos) -> tuple[float, float]:
        h = self.height()
        cents = (h / 2 - pos.y()) / (h / 2) * RANGE
        return max(0.0, self.roll.beat_of(pos.x())), max(-RANGE, min(RANGE, cents))

    def _y(self, cents: float) -> float:
        h = self.height()
        return h / 2 - cents / RANGE * (h / 2)

    # ------------------------------------------------------------ rato
    def mousePressEvent(self, e):
        pos = e.position()
        if pos.x() < KEY_W or e.button() not in (Qt.LeftButton, Qt.RightButton):
            return
        self.roll._push_undo()
        self._erasing = e.button() == Qt.RightButton
        self._last = self._to_data(pos)
        self._apply(self._last, self._last)

    def mouseMoveEvent(self, e):
        if self._last is None:
            return
        cur = self._to_data(e.position())
        self._apply(self._last, cur)
        self._last = cur

    def mouseReleaseEvent(self, e):
        if self._last is not None:
            self._last = None
            self.roll.changed.emit()

    def _apply(self, a, b):
        if self._erasing:
            pc.erase(self.points(), a[0], b[0])
        else:
            pc.paint(self.points(), a[0], a[1], b[0], b[1])
        self.update()

    # ---------------------------------------------------------- desenho
    def resizeEvent(self, e):
        self.btn.move(8, self.height() - self.btn.height() - 6)
        super().resizeEvent(e)

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(th.roll_bg))
        grid = QColor(th.grid)
        roll = self.roll
        bpb = roll.project.beats_per_bar
        # linhas verticais (tempos e compassos), alinhadas com o piano roll
        for b in range(max(0, int(roll.beat_of(KEY_W))), int(roll.beat_of(w)) + 2):
            grid.setAlpha(120 if b % bpb == 0 else 40)
            p.setPen(grid)
            x = int(roll.x_of(b))
            p.drawLine(x, 0, x, h)
        # linhas de cêntimos: centro (0), ±100, ±200
        for c in (-200, -100, 0, 100, 200):
            grid.setAlpha(150 if c == 0 else 45)
            p.setPen(QPen(grid, 1))
            p.drawLine(KEY_W, int(self._y(c)), w, int(self._y(c)))
        # curva da faixa atual
        pts = self.points()
        if pts:
            xs = np.arange(KEY_W, w, 2.0)
            cents = pc.sample(pts, [roll.beat_of(x) for x in xs])
            col = QColor(roll.track.color)
            poly = [QPointF(float(x), self._y(float(c))) for x, c in zip(xs, cents)]
            area = QPolygonF([QPointF(KEY_W, self._y(0))] + poly + [QPointF(w, self._y(0))])
            fill = QColor(col)
            fill.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(fill)
            p.drawPolygon(area)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col.lighter(130), 2))
            p.drawPolyline(QPolygonF(poly))
        # marcador de início + cursor de reprodução (como no piano roll)
        for beat, color in ((roll.start_beat, "#4cd964"), (roll.playhead, th.playhead)):
            if beat is not None and roll.x_of(beat) >= KEY_W:
                p.setPen(QPen(QColor(color), 2))
                p.drawLine(int(roll.x_of(beat)), 0, int(roll.x_of(beat)), h)
        # coluna da esquerda
        p.fillRect(0, 0, KEY_W, h, QColor(th.panel2))
        p.setPen(QColor(th.accent))
        p.drawText(QRectF(8, 4, KEY_W - 12, 18), Qt.AlignLeft | Qt.AlignVCenter, tr("Pitch (cêntimos)"))
        p.setPen(QColor(th.dim))
        for c in (200, 0, -200):
            p.drawText(QRectF(0, self._y(c) - 8, KEY_W - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{c:+d}" if c else "0")
