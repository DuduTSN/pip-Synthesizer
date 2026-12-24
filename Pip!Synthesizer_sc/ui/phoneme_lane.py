"""Timing dos fonemas por baixo do piano roll (ligar/desligar com o botão «Timing dos fonemas»).

Cada nota mostra a(s) consonante(s) (antes do início da nota) e a vogal (até ao fim da nota).
Arraste a ponta esquerda da consonante para a alongar/encurtar (muda «cons» da nota, 25–400 %).
Duplo-clique na consonante repõe 100 %. O eixo horizontal acompanha o piano roll.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from core.i18n import tr
from core.phonemes import CONS_DUR, split_note
from ui import theme
from ui.metrics import PIANO_KEY_W as KEY_W

BOX_H = 30
GRIP = 6          # tolerância (px) para agarrar a ponta da consonante
CONS_MIN, CONS_MAX = 0.25, 4.0


class PhonemeLane(QWidget):
    def __init__(self, roll, parent=None):
        super().__init__(parent)
        self.roll = roll
        self.setMinimumHeight(64)
        self.setMouseTracking(True)
        self._drag = None      # nota cuja consonante está a ser arrastada
        self._undone = False
        roll.viewChanged.connect(self.update)
        roll.changed.connect(self.update)
        theme.bus.changed.connect(self.update)

    # ------------------------------------------------------------ geometria
    def _layout(self):
        """[(nota, consoantes, corpo, retângulo da consoante | None, retângulo do corpo)] da faixa atual."""
        r, h = self.roll, self.height()
        y, tempo = (h - BOX_H) / 2, r.project.tempo
        notes = sorted(r.notes, key=lambda n: n.start)
        out = []
        for i, n in enumerate(notes):
            lead, body = split_note(n)
            base = CONS_DUR * len(lead) * tempo / 60.0           # beats, a 100 %
            L = base * n.cons
            if i and lead:                                       # como no motor: no máx. metade da distância
                L = min(L, max(0.5 * (n.start - notes[i - 1].start), 0.0)) if self._drag is not n else L
            x0, x1, x2 = r.x_of(n.start - L), r.x_of(n.start), r.x_of(n.end)
            crect = QRectF(x0, y, x1 - x0 - 1, BOX_H) if lead else None
            out.append((n, lead, body, crect, QRectF(x1, y, max(x2 - x1 - 1, 2), BOX_H), base))
        return out

    def _hit(self, pos):
        for n, lead, body, c, b, base in reversed(self._layout()):
            if c is not None and abs(pos.x() - c.left()) <= GRIP and c.top() <= pos.y() <= c.bottom():
                return n, "cons", base
            if (c is not None and c.contains(pos)) or b.contains(pos):
                return n, "body", base
        return None, None, 0.0

    # ------------------------------------------------------------ rato
    def mousePressEvent(self, e):
        pos = e.position()
        if pos.x() < KEY_W or e.button() != Qt.LeftButton:
            return
        n, part, _ = self._hit(pos)
        if n is None:
            self.roll._select([])
            return
        self.roll._select([n], n)
        if part == "cons":
            self._drag, self._undone = n, False

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._drag is not None:
            n = self._drag
            lead, _ = split_note(n)
            base = CONS_DUR * len(lead) * self.roll.project.tempo / 60.0
            cons = (n.start - self.roll.beat_of(pos.x())) / base if base else 1.0
            cons = round(min(max(cons, CONS_MIN), CONS_MAX) * 20) / 20     # passos de 5 %
            if abs(cons - n.cons) > 1e-9:
                if not self._undone:
                    self.roll._push_undo()
                    self._undone = True
                n.cons = cons
                self.update()
            return
        _, part, _ = self._hit(pos)
        self.setCursor(Qt.SizeHorCursor if part == "cons" else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            if self._undone:
                self.roll.changed.emit()

    def mouseDoubleClickEvent(self, e):
        n, part, _ = self._hit(e.position())
        if n is not None and part == "cons" and abs(n.cons - 1.0) > 1e-9:
            self.roll._push_undo()
            n.cons = 1.0
            self.roll.changed.emit()
            self.update()

    # ---------------------------------------------------------- desenho
    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(th.roll_bg))
        roll, grid = self.roll, QColor(th.grid)
        bpb = roll.project.beats_per_bar
        for b in range(max(0, int(roll.beat_of(KEY_W))), int(roll.beat_of(w)) + 2):
            grid.setAlpha(120 if b % bpb == 0 else 40)
            p.setPen(grid)
            x = int(roll.x_of(b))
            p.drawLine(x, 0, x, h)

        f = QFont()
        f.setPixelSize(11)
        p.setFont(f)
        fm = QFontMetrics(f)
        p.setRenderHint(QPainter.Antialiasing)
        col = QColor(roll.track.color)
        for n, lead, body, c, b, base in self._layout():
            if b.right() < KEY_W or (c or b).left() > w:
                continue
            sel = roll.is_sel(n)
            edge = QPen(QColor("#ffffff") if sel else col.darker(190), 2 if sel else 1)
            for rect, toks, tone in ((c, lead, col.darker(135)), (b, body, col.lighter(125))):
                if rect is None:
                    continue
                p.setPen(edge)
                p.setBrush(tone)
                p.drawRoundedRect(rect, 4, 4)
                if rect.width() > 12 and toks:
                    p.setPen(QColor("#ffffff") if rect is c else QColor("#222233"))
                    p.drawText(rect.adjusted(3, 0, -3, 0), Qt.AlignCenter,
                               fm.elidedText(" ".join(toks), Qt.ElideRight, int(rect.width() - 6)))
            if c is not None:     # pega para arrastar
                p.setPen(QPen(QColor("#ffffff"), 2))
                p.drawLine(int(c.left()) + 1, int(c.top()) + 6, int(c.left()) + 1, int(c.bottom()) - 6)
                if self._drag is n or abs(n.cons - 1.0) > 1e-9:
                    p.setPen(QColor(th.dim))
                    p.drawText(QRectF(c.left() - 10, c.top() - 15, max(c.width(), 40), 14), Qt.AlignLeft,
                               f"{round(n.cons * 100)}%")

        # coluna esquerda
        p.setRenderHint(QPainter.Antialiasing, False)
        p.fillRect(0, 0, KEY_W, h, QColor(th.panel2))
        p.setPen(QColor(th.accent))
        p.drawText(QRectF(8, 0, KEY_W - 12, h), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap,
                   tr("Timing dos fonemas") + "\n" + tr("arraste a ponta da consonante"))
