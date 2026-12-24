"""Vista de faixas à Vocaloid: cabeçalhos (nome, M/S, volume), régua e arranjo com «partes»."""
from __future__ import annotations

import copy

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QFrame, QLabel, QMenu, QPushButton, QSlider, QToolButton, QVBoxLayout,
                               QWidget)

from core.i18n import tr
from ui import icons, theme
from ui.metrics import LEFT_W, PIANO_KEY_W, RULER_H, TRACK_H


class TrackRow(QFrame):
    selected = Signal(int)
    editRequested = Signal(int)
    contextRequested = Signal(int, object)
    changed = Signal()

    def __init__(self, index: int, track, current: bool, parent=None):
        super().__init__(parent)
        self.index, self.track, self.current = index, track, current
        self.setFixedSize(LEFT_W, TRACK_H)
        self.name = QLabel(track.name, self)
        self.name.setGeometry(16, 4, LEFT_W - 22, 18)
        f = self.name.font()
        f.setBold(True)
        self.name.setFont(f)
        self.sing = QLabel(track.singer_name or tr("sem cantor"), self)
        self.sing.setGeometry(16, 21, LEFT_W - 22, 14)
        f2 = self.sing.font()
        f2.setPointSize(8)
        self.sing.setFont(f2)
        self.sing.setStyleSheet(f"color:{theme.current().dim};")
        self.btn_m = QToolButton(self)
        self.btn_m.setObjectName("mute")
        self.btn_m.setText("M")
        self.btn_m.setCheckable(True)
        self.btn_m.setChecked(track.mute)
        self.btn_m.setGeometry(16, TRACK_H - 20, 22, 16)
        self.btn_m.setToolTip(tr("Silenciar faixa"))
        self.btn_s = QToolButton(self)
        self.btn_s.setObjectName("solo")
        self.btn_s.setText("S")
        self.btn_s.setCheckable(True)
        self.btn_s.setChecked(track.solo)
        self.btn_s.setGeometry(42, TRACK_H - 20, 22, 16)
        self.btn_s.setToolTip(tr("Solo"))
        self.vol = QSlider(Qt.Horizontal, self)
        self.vol.setRange(0, 150)
        self.vol.setValue(int(track.volume * 100))
        self.vol.setGeometry(72, TRACK_H - 21, LEFT_W - 84, 18)
        self.vol.setToolTip(tr("Volume"))
        self.btn_m.toggled.connect(self._mute)
        self.btn_s.toggled.connect(self._solo)
        self.vol.valueChanged.connect(self._volume)

    def _mute(self, v):
        self.track.mute = bool(v)
        self.changed.emit()

    def _solo(self, v):
        self.track.solo = bool(v)
        self.changed.emit()

    def _volume(self, v):
        self.track.volume = v / 100.0
        self.changed.emit()

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(th.panel2 if self.current else th.panel))
        p.fillRect(0, 0, 8, TRACK_H, QColor(self.track.color))
        if self.current:
            p.fillRect(8, 0, 3, TRACK_H, QColor(th.accent))
        p.setPen(QColor(th.border))
        p.drawLine(0, TRACK_H - 1, LEFT_W, TRACK_H - 1)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.selected.emit(self.index)

    def mouseDoubleClickEvent(self, e):
        self.editRequested.emit(self.index)

    def contextMenuEvent(self, e):
        self.contextRequested.emit(self.index, e.globalPos())


class TrackList(QWidget):
    trackSelected = Signal(int)
    trackEdit = Signal(int)
    trackAdd = Signal()
    trackRemove = Signal(int)
    trackDuplicate = Signal(int)
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(LEFT_W)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.rows: list[TrackRow] = []
        self.add_btn = QPushButton("  " + tr("Nova faixa"))
        self.add_btn.setObjectName("addtrack")
        self.add_btn.setIconSize(QSize(14, 14))
        icons.bind(self.add_btn, "plus", normal="accent", active="accent", size=14)
        self.add_btn.setFixedHeight(30)
        self.add_btn.clicked.connect(self.trackAdd.emit)
        self.lay.addWidget(self.add_btn)
        self.lay.addStretch(1)

    def set_project(self, project, current: int):
        for r in self.rows:
            self.lay.removeWidget(r)
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        for i, t in enumerate(project.tracks):
            r = TrackRow(i, t, i == current)
            r.selected.connect(self.trackSelected.emit)
            r.editRequested.connect(self.trackEdit.emit)
            r.contextRequested.connect(self._menu)
            r.changed.connect(self.changed.emit)
            self.lay.insertWidget(i, r)
            self.rows.append(r)
        self.setMinimumHeight(len(project.tracks) * TRACK_H + 30)

    def _menu(self, index, pos):
        m = QMenu(self)
        m.addAction(tr("Propriedades da faixa…"), lambda: self.trackEdit.emit(index))
        m.addAction(tr("Duplicar faixa"), lambda: self.trackDuplicate.emit(index))
        m.addSeparator()
        m.addAction(tr("Remover faixa"), lambda: self.trackRemove.emit(index))
        m.exec(pos)


class Arrangement(QWidget):
    """Blocos («partes») de cada faixa ao longo do tempo, alinhados com o piano roll."""
    trackSelected = Signal(int)

    def __init__(self, roll, parent=None):
        super().__init__(parent)
        self.roll = roll
        self.project = roll.project
        self.current = 0
        theme.bus.changed.connect(self.update)

    def set_project(self, project, current: int):
        self.project, self.current = project, current
        self.setMinimumHeight(len(project.tracks) * TRACK_H + 30)
        self.update()

    def X(self, beat: float) -> float:
        return self.roll.x_of(beat) - PIANO_KEY_W

    def parts(self, track):
        gap = self.project.beats_per_bar
        out = []
        for n in sorted(track.notes, key=lambda n: n.start):
            if out and n.start - out[-1][1] <= gap:
                out[-1][1] = max(out[-1][1], n.end)
                out[-1][2].append(n)
            else:
                out.append([n.start, n.end, [n]])
        return out

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(th.roll_bg))
        bpb = self.project.beats_per_bar
        grid = QColor(th.grid)
        for i, t in enumerate(self.project.tracks):
            y = i * TRACK_H
            if i == self.current:
                c = QColor(th.accent)
                c.setAlpha(28)
                p.fillRect(0, y, w, TRACK_H, c)
            grid.setAlpha(50)
            p.setPen(grid)
            p.drawLine(0, y + TRACK_H - 1, w, y + TRACK_H - 1)
        bar = max(0, int(self.roll.beat_of(LEFT_W) // bpb))
        while self.X(bar * bpb) < w:
            grid.setAlpha(60)
            p.setPen(grid)
            x = int(self.X(bar * bpb))
            p.drawLine(x, 0, x, h)
            bar += 1
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont()
        f.setPixelSize(10)
        p.setFont(f)
        for i, t in enumerate(self.project.tracks):
            y = i * TRACK_H
            col = QColor(t.color)
            dim = t.mute
            for start, end, notes in self.parts(t):
                r = QRectF(self.X(start), y + 6, max(6.0, (end - start) * self.roll.beat_w), TRACK_H - 13)
                if r.right() < 0 or r.left() > w:
                    continue
                g = QLinearGradient(r.topLeft(), r.bottomLeft())
                g.setColorAt(0, col.lighter(125))
                g.setColorAt(1, col.darker(130))
                p.setOpacity(0.35 if dim else 1.0)
                p.setPen(QPen(col.darker(170), 1))
                p.setBrush(g)
                p.drawRoundedRect(r, 5, 5)
                lo = min(n.pitch for n in notes)
                hi = max(n.pitch for n in notes)
                span = max(hi - lo, 1)
                p.setPen(QPen(QColor(255, 255, 255, 220), 2))
                for n in notes:
                    yy = r.bottom() - 5 - (n.pitch - lo) / span * (r.height() - 14)
                    p.drawLine(QPointF(self.X(n.start), yy), QPointF(self.X(n.end), yy))
                p.setPen(QColor(0, 0, 0, 150))
                p.drawText(QPointF(r.left() + 5, r.top() + 11), t.name)
                p.setOpacity(1.0)
        # cursor
        for beat, color, dash in ((self.roll.start_beat, QColor("#4cd964"), True),
                                  (self.roll.playhead, QColor(th.playhead), False)):
            if beat is None:
                continue
            x = self.X(beat)
            if x >= 0:
                p.setPen(QPen(color, 2, Qt.DashLine if dash else Qt.SolidLine))
                p.drawLine(int(x), 0, int(x), h)

    def mousePressEvent(self, e):
        i = int(e.position().y() // TRACK_H)
        if 0 <= i < len(self.project.tracks):
            self.trackSelected.emit(i)


class Ruler(QWidget):
    """Régua de compassos por cima das faixas; clique define o ponto de início."""

    def __init__(self, roll, parent=None):
        super().__init__(parent)
        self.roll = roll
        self.setFixedHeight(RULER_H + 2)
        theme.bus.changed.connect(self.update)

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        w = self.width()
        p.fillRect(0, 0, w, self.height(), QColor(th.panel2))
        p.setPen(QColor(th.accent))
        p.drawText(QRectF(10, 0, LEFT_W - 10, self.height()), Qt.AlignVCenter | Qt.AlignLeft, tr("FAIXAS"))
        p.setPen(QColor(th.dim))
        bpb = self.roll.project.beats_per_bar
        spb = 60.0 / self.roll.project.tempo
        bar = max(0, int(self.roll.beat_of(PIANO_KEY_W) // bpb))
        while self.roll.x_of(bar * bpb) - PIANO_KEY_W + LEFT_W < w:
            x = int(self.roll.x_of(bar * bpb) - PIANO_KEY_W + LEFT_W)
            if x >= LEFT_W - 1:
                sec = bar * bpb * spb
                p.drawLine(x, 5, x, self.height())
                p.drawText(x + 4, 15, f"{bar + 1}   {int(sec // 60)}:{int(sec % 60):02d}")
            bar += 1
        for beat, color in ((self.roll.start_beat, "#4cd964"), (self.roll.playhead, th.playhead)):
            if beat is None:
                continue
            x = self.roll.x_of(beat) - PIANO_KEY_W + LEFT_W
            if x >= LEFT_W:
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor(color), 2))
                p.drawLine(int(x), 0, int(x), self.height())
                p.setBrush(QColor(color))
                p.drawPolygon(QPolygonF([QPointF(x - 5, 0), QPointF(x + 5, 0), QPointF(x, 8)]))

    def _set(self, e):
        x = e.position().x()
        if x >= LEFT_W:
            piano_x = x - LEFT_W + PIANO_KEY_W
            self.roll.set_start_beat(self.roll._snap(self.roll.beat_of(piano_x)))

    def mousePressEvent(self, e):
        self._set(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._set(e)
