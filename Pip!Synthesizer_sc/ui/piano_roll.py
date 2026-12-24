"""Piano roll: edita as notas da faixa atual; mostra as outras faixas em «fantasma»."""
from __future__ import annotations

import copy

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QLinearGradient, QPainter, QPen
from PySide6.QtGui import QPolygonF, QShortcut
from PySide6.QtWidgets import (QAbstractScrollArea, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame,
                               QInputDialog, QLabel, QLineEdit)

from core import pitchcurve as pcurve
from core.i18n import tr
from core.project import Note, Project
from ui import theme
from ui.metrics import PIANO_KEY_W as KEY_W, RULER_H

ROW_H = 16
PITCH_MIN, PITCH_MAX = 24, 108  # C1 .. C8
BLACK = {1, 3, 6, 8, 10}

# Área de transferência das notas (partilhada entre faixas): (início relativo, duração, pitch, letra)
_CLIP: list[tuple] = []


class NoteDialog(QDialog):
    """Letra, fonemas à mão e duração da consonante de uma nota (vale para todos os motores)."""

    def __init__(self, note, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Nota: sílaba e fonemas"))
        f = QFormLayout(self)
        self.lyric = QLineEdit(note.lyric)
        self.ph = QLineEdit(note.phonemes)
        self.ph.setPlaceholderText(tr("vazio = automático; ex.: k a  /  sh i  /  HH AH"))
        self.cons = QDoubleSpinBox(minimum=25, maximum=400, singleStep=10, decimals=0, suffix=" %")
        self.cons.setValue(round(note.cons * 100))
        hint = QLabel(tr("Fonemas à mão: em DiffSinger e NNSVS são os fonemas do modelo; num voicebank UTAU "
                         "são o alias (colado ou com espaços). A consonante não tem efeito no NNSVS, "
                         "porque o modelo decide os tempos."))
        hint.setWordWrap(True)
        f.addRow(tr("Sílaba / alias:"), self.lyric)
        f.addRow(tr("Fonemas:"), self.ph)
        f.addRow(tr("Duração da consonante:"), self.cons)
        f.addRow(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        return self.lyric.text().strip(), " ".join(self.ph.text().split()), self.cons.value() / 100.0


class PianoRoll(QAbstractScrollArea):
    changed = Signal()          # notas alteradas
    playheadSet = Signal(float)  # clique na régua (beats)
    viewChanged = Signal()      # scroll/zoom (para sincronizar a vista de faixas)
    toolChanged = Signal(str)   # «brush» (pincel) ou «select» (selecionar)
    timingToggled = Signal()    # tecla P: mostrar/esconder o timing dos fonemas

    def __init__(self, project: Project, parent=None):
        super().__init__(parent)
        self.project = project
        self.ti = 0
        self.beat_w = 80.0
        self.snap = 1.0
        self.last_len = 1.0
        self.sel: list[Note] = []            # notas selecionadas
        self.selected: Note | None = None    # a «principal» (a que foi clicada; manda no redimensionar)
        self.tool = "brush"
        self._erase_pushed = False
        self._pending = None     # cópia das notas antes de uma edição ainda não confirmada (desfazer)
        self._edited = False
        self._orig: dict = {}    # id(nota) -> (início, pitch, duração) no começo do arrasto
        self._marquee: QRectF | None = None
        self._mq0 = QPointF()
        self._mq_base: list[Note] = []
        self.playhead: float | None = None
        self.start_beat = 0.0
        self.show_pitch_lines = False   # botão «Linhas de pitch» da barra de topo
        self._mode = None
        self._grab = 0.0
        self._undo: list = []
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFrameShape(QFrame.NoFrame)
        QShortcut(QKeySequence.Undo, self, activated=self.undo)
        self.horizontalScrollBar().valueChanged.connect(self._view_changed)
        self.verticalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.changed.connect(self.viewport().update)   # a curva muda fora do roll (barra de pitch)
        theme.bus.changed.connect(self.viewport().update)
        self._update_bars()
        self.verticalScrollBar().setValue((PITCH_MAX - 76) * ROW_H)

    # ------------------------------------------------------------ modelo
    @property
    def track(self):
        return self.project.tracks[self.ti]

    @property
    def notes(self) -> list[Note]:
        return self.track.notes

    def set_project(self, project: Project, ti: int = 0):
        self.project, self.ti, self._undo = project, ti, []
        self.sel, self.selected = [], None
        self._update_bars()
        self.viewport().update()
        self.viewChanged.emit()

    def set_track(self, ti: int):
        self.ti = max(0, min(ti, len(self.project.tracks) - 1))
        self.sel, self.selected = [], None
        self.viewport().update()

    def set_show_pitch_lines(self, on: bool):
        """Botão «Linhas de pitch» da barra de topo: mostra a curva da faixa por cima das notas."""
        on = bool(on)
        if on != self.show_pitch_lines:
            self.show_pitch_lines = on
            self.viewport().update()

    def _push_undo(self):
        self._undo.append([
            (copy.deepcopy(t.notes), copy.deepcopy(t.pitch), copy.deepcopy(self.project.engine))
            for t in self.project.tracks
        ])
        del self._undo[:-100]

    def undo(self):
        if self._undo:
            snap = self._undo.pop()
            if len(snap) == len(self.project.tracks):
                engine = None
                for i, (t, state) in enumerate(zip(self.project.tracks, snap)):
                    if len(state) == 3:
                        ns, pt, engine = state
                    else:
                        ns, pt = state
                        engine = None
                    t.notes, t.pitch = ns, pt
                if engine is not None:
                    self.project.engine = engine
            self.sel, self.selected = [], None
            self._update_bars()
            self.viewport().update()
            self.changed.emit()

    # ----------------------------------------------------- seleção e edição
    def is_sel(self, n: Note) -> bool:
        return any(n is s for s in self.sel)   # por identidade (duas notas iguais não são a mesma)

    def _select(self, notes, primary: Note | None = None):
        self.sel = list(notes)
        self.selected = primary if primary is not None and self.is_sel(primary) else (
            self.sel[-1] if self.sel else None)
        self.viewport().update()

    def _remove(self, targets):
        ids = {id(n) for n in targets}
        self.track.notes = [n for n in self.track.notes if id(n) not in ids]

    def _begin_edit(self):
        """Guarda o estado atual; só entra no «desfazer» se a edição mudar mesmo alguma coisa."""
        self._pending = [
            (copy.deepcopy(t.notes), copy.deepcopy(t.pitch), copy.deepcopy(self.project.engine))
            for t in self.project.tracks
        ]
        self._edited = False

    def _commit_edit(self):
        if self._pending is not None:
            self._undo.append(self._pending)
            del self._undo[:-100]
            self._pending = None
        self._edited = True

    def set_tool(self, tool: str):
        if tool in ("brush", "select", "erase") and tool != self.tool:
            self.tool = tool
            self.viewport().setCursor(Qt.ArrowCursor)
            self.toolChanged.emit(tool)

    def select_all(self):
        self._select(list(self.notes))

    def delete_selected(self):
        if not self.sel:
            return
        self._push_undo()
        self._remove(self.sel)
        self._select([])
        self.changed.emit()
        self._update_bars()

    def copy_selected(self):
        if not self.sel:
            return
        t0 = min(n.start for n in self.sel)
        _CLIP[:] = [(n.start - t0, n.length, n.pitch, n.lyric, n.phonemes, n.cons) for n in sorted(self.sel, key=lambda n: n.start)]

    def cut_selected(self):
        self.copy_selected()
        self.delete_selected()

    def paste(self):
        """Cola no ponto de início (marcador verde); se já houver as mesmas notas aí, logo a seguir."""
        if not _CLIP:
            return
        block = max(c[0] + c[1] for c in _CLIP)
        taken = {(round(n.start, 4), n.pitch) for n in self.notes}
        target = self.start_beat
        for _ in range(500):
            if not any((round(target + d, 4), p) in taken for d, _, p, *_r in _CLIP):
                break
            target += block
        self._push_undo()
        new = [Note(target + d, ln, p, ly, ph, cs) for d, ln, p, ly, ph, cs in _CLIP]
        self.notes.extend(new)
        self._select(new)
        self.changed.emit()
        self._update_bars()

    def transpose(self, semitones: int):
        """Sobe/desce as notas selecionadas (mantém os intervalos entre elas)."""
        if not self.sel or any(not PITCH_MIN <= n.pitch + semitones <= PITCH_MAX for n in self.sel):
            return
        self._push_undo()
        for n in self.sel:
            n.pitch += semitones
        self.changed.emit()
        self.viewport().update()

    def insert_lyrics(self, text: str):
        """Atribui sílabas (separadas por espaço) às notas da faixa atual, por ordem."""
        words = text.split()
        notes = sorted(self.notes, key=lambda n: n.start)
        if not words or not notes:
            return
        self._push_undo()
        for n, w in zip(notes, words):
            n.lyric = w
        self.viewport().update()
        self.changed.emit()

    def set_start_beat(self, beat: float):
        self.start_beat = max(0.0, beat)
        self.playheadSet.emit(self.start_beat)
        self.viewport().update()
        self.viewChanged.emit()

    # ------------------------------------------------------- coordenadas
    def total_beats(self) -> float:
        bpb = self.project.beats_per_bar
        return max(32 * bpb, (int(self.project.end_beat / bpb) + 9) * bpb)

    def _update_bars(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        tw = int(self.total_beats() * self.beat_w)
        th = (PITCH_MAX - PITCH_MIN + 1) * ROW_H
        hb, vb = self.horizontalScrollBar(), self.verticalScrollBar()
        hb.setRange(0, max(0, tw - (vw - KEY_W)))
        hb.setPageStep(max(1, vw - KEY_W))
        vb.setRange(0, max(0, th - (vh - RULER_H)))
        vb.setPageStep(max(1, vh - RULER_H))

    def _view_changed(self, *_):
        self.viewport().update()
        self.viewChanged.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_bars()
        self.viewChanged.emit()

    def x_of(self, beat: float) -> float:
        return KEY_W + beat * self.beat_w - self.horizontalScrollBar().value()

    def beat_of(self, x: float) -> float:
        return (x - KEY_W + self.horizontalScrollBar().value()) / self.beat_w

    def y_of(self, pitch: int) -> float:
        return RULER_H + (PITCH_MAX - pitch) * ROW_H - self.verticalScrollBar().value()

    def pitch_of(self, y: float) -> int:
        p = PITCH_MAX - int((y - RULER_H + self.verticalScrollBar().value()) // ROW_H)
        return max(PITCH_MIN, min(PITCH_MAX, p))

    def _snap(self, beat: float) -> float:
        return max(0.0, round(beat / self.snap) * self.snap)

    def _rect(self, n: Note) -> QRectF:
        return QRectF(self.x_of(n.start), self.y_of(n.pitch), n.length * self.beat_w, ROW_H)

    def _note_at(self, pos):
        for n in reversed(self.notes):
            if self._rect(n).contains(pos):
                return n
        return None

    def _y_of_f(self, pitch: float) -> float:
        """y de um pitch não inteiro (para desenhar a curva de cêntimos por cima das notas)."""
        return RULER_H + (PITCH_MAX - pitch) * ROW_H - self.verticalScrollBar().value()

    def _paint_pitch_lines(self, p: QPainter, w: int):
        """Desenha a curva de pitch da faixa (cêntimos) sobre cada nota da faixa atual.

        A curva é relativa ao pitch da nota (0 = afinação exata da nota), por isso o traço
        ondula por dentro do retângulo da nota; o contorno escuro garante contraste nas notas
        claras e escuras.
        """
        pts = self.track.pitch
        p.setRenderHint(QPainter.Antialiasing)
        under, top = QPen(QColor(0, 0, 0, 155), 3.0), QPen(QColor("#ffffff"), 1.6)
        for n in self.notes:
            r = self._rect(n)
            if r.right() < KEY_W or r.left() > w:
                continue
            x0, x1 = max(r.left(), KEY_W), min(r.right(), w)
            if x1 - x0 < 2:
                continue
            xs = np.arange(x0, x1 + 0.5, 2.0)
            cents = pcurve.sample(pts, [self.beat_of(float(x)) for x in xs])
            poly = QPolygonF([QPointF(float(x), self._y_of_f(n.pitch + float(c) / 100.0))
                              for x, c in zip(xs, cents)])
            p.setPen(under)
            p.drawPolyline(poly)
            p.setPen(top)
            p.drawPolyline(poly)

    # ----------------------------------------------------------- desenho
    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self.viewport())
        w, h = self.viewport().width(), self.viewport().height()
        p.fillRect(0, 0, w, h, QColor(th.roll_bg))
        grid = QColor(th.grid)

        # linhas coloridas (uma cor por nota musical)
        for pitch in range(PITCH_MIN, PITCH_MAX + 1):
            y = self.y_of(pitch)
            if y + ROW_H < RULER_H or y > h:
                continue
            pc = pitch % 12
            p.fillRect(QRectF(KEY_W, y, w - KEY_W, ROW_H), th.row_color(pc, pc in BLACK))
            grid.setAlpha(72 if pc == 0 else 20)
            p.setPen(grid)
            p.drawLine(KEY_W, int(y), w, int(y))

        # grelha vertical
        bpb = self.project.beats_per_bar
        b0, b1 = max(0, int(self.beat_of(KEY_W))), int(self.beat_of(w)) + 1
        step = self.snap if self.snap * self.beat_w >= 12 else 1.0
        b = int(b0 / step) * step
        while b <= b1:
            x = self.x_of(b)
            whole = abs(b - round(b)) < 1e-6
            bar = whole and int(round(b)) % bpb == 0
            grid.setAlpha(88 if bar else 42 if whole else 18)
            p.setPen(grid)
            p.drawLine(int(x), RULER_H, int(x), h)
            b += step

        p.setRenderHint(QPainter.Antialiasing)
        # notas das outras faixas (fantasma)
        for i, t in enumerate(self.project.tracks):
            if i == self.ti or t.mute:
                continue
            col = QColor(t.color)
            col.setAlpha(75)
            for n in t.notes:
                r = self._rect(n)
                if r.right() < KEY_W or r.left() > w:
                    continue
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(r.adjusted(0, 2, -1, -2), 3, 3)
        # notas da faixa atual
        f = QFont()
        f.setPixelSize(11)
        p.setFont(f)
        fm = QFontMetrics(f)
        base = QColor(self.track.color)
        for n in self.notes:
            r = self._rect(n)
            if r.right() < KEY_W or r.left() > w or r.bottom() < RULER_H or r.top() > h:
                continue
            body = r.adjusted(0, 1, -1, -1)
            sel = self.is_sel(n)
            gradient = QLinearGradient(body.topLeft(), body.bottomLeft())
            gradient.setColorAt(0, base.lighter(150 if sel else 125))
            gradient.setColorAt(1, base.darker(115))
            p.setPen(QPen(QColor("#ffffff") if sel else base.darker(190), 2 if sel else 1))
            p.setBrush(gradient)
            p.drawRoundedRect(body, 4, 4)
            if r.width() > 24:
                text_width = min(body.width() - 6, fm.horizontalAdvance(n.lyric) + 10)
                tag = QRectF(body.left() + 3, body.top() + 2, text_width, body.height() - 4)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 235))
                p.drawRoundedRect(tag, 3, 3)
                p.setPen(QColor("#222233"))
                p.drawText(tag, Qt.AlignCenter, n.lyric)

        if self._marquee is not None:  # retângulo de seleção
            acc = QColor(th.accent)
            p.setPen(QPen(acc, 1, Qt.DashLine))
            acc.setAlpha(45)
            p.setBrush(acc)
            p.drawRect(self._marquee)

        # linhas de pitch da faixa por cima das notas (botão «Linhas de pitch» do topo)
        if self.show_pitch_lines and self.track.pitch:
            self._paint_pitch_lines(p, w)

        # régua
        p.setRenderHint(QPainter.Antialiasing, False)
        p.fillRect(KEY_W, 0, w - KEY_W, RULER_H, QColor(th.panel2))
        p.setPen(QColor(th.dim))
        bar_i = max(0, int(self.beat_of(KEY_W) // bpb))
        while self.x_of(bar_i * bpb) < w:
            x = self.x_of(bar_i * bpb)
            if x >= KEY_W - 1:
                p.drawText(int(x) + 4, 15, str(bar_i + 1))
                p.drawLine(int(x), 4, int(x), RULER_H)
            bar_i += 1

        # início e cursor de reprodução
        x = self.x_of(self.start_beat)
        if x >= KEY_W:
            p.setPen(QPen(QColor("#4cd964"), 2, Qt.DashLine))
            p.drawLine(int(x), 0, int(x), h)
        if self.playhead is not None:
            x = self.x_of(self.playhead)
            if x >= KEY_W:
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor(th.playhead), 2))
                p.drawLine(int(x), 0, int(x), h)
                p.setBrush(QColor(th.playhead))
                p.drawPolygon(QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 9)]))
                p.setRenderHint(QPainter.Antialiasing, False)

        # teclado (coluna esquerda)
        p.fillRect(0, 0, KEY_W, h, QColor(th.key_white))
        kf = QFont()
        kf.setPixelSize(10)
        p.setFont(kf)
        for pitch in range(PITCH_MIN, PITCH_MAX + 1):
            y = self.y_of(pitch)
            if y + ROW_H < RULER_H or y > h:
                continue
            pc = pitch % 12
            if pc in BLACK:
                p.fillRect(QRectF(0, y, KEY_W * 0.62, ROW_H - 1), QColor(th.key_black))
            else:
                p.setPen(QColor(0, 0, 0, 50))
                p.drawLine(0, int(y + ROW_H - 1), KEY_W, int(y + ROW_H - 1))
            if pc == 0:
                p.setPen(QColor("#44475a"))
                p.drawText(QRectF(0, y, KEY_W - 6, ROW_H), Qt.AlignVCenter | Qt.AlignRight,
                           f"C{pitch // 12 - 1}")
        p.fillRect(0, 0, KEY_W, RULER_H, QColor(th.panel2))
        p.setPen(QColor(th.accent))
        p.setFont(f)
        p.drawText(QRectF(5, 0, KEY_W - 9, RULER_H), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(self.track.name, Qt.ElideRight, KEY_W - 9))

    # ------------------------------------------------------------ rato
    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        if pos.y() < RULER_H and pos.x() >= KEY_W:
            self.set_start_beat(self._snap(self.beat_of(pos.x())))
            return
        if pos.x() < KEY_W:
            return
        n = self._note_at(pos)
        additive = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        if e.button() == Qt.RightButton:
            if n:
                targets = list(self.sel) if self.is_sel(n) else [n]
                self._push_undo()
                self._remove(targets)
                self._select([])
                self.changed.emit()
            self.viewport().update()
            return
        if e.button() == Qt.LeftButton and self.tool == "erase":
            self._erase_pushed = False
            self._mode = "erase"
            self._erase_at(pos)
            return
        if e.button() != Qt.LeftButton:
            return
        self._pending, self._edited = None, False
        if n:
            if additive and self.is_sel(n):      # Ctrl/Shift+clique numa nota selecionada: tira-a
                self._select([s for s in self.sel if s is not n])
                return
            if additive:
                self._select(self.sel + [n], n)
            elif not self.is_sel(n):
                self._select([n], n)
            else:
                self.selected = n
            r = self._rect(n)
            self._mode = "resize" if pos.x() > r.right() - 7 else "move"
            self._grab = self.beat_of(pos.x()) - n.start
            self._orig = {id(s): (s.start, s.pitch, s.length) for s in self.sel}
            self._begin_edit()
        elif self.tool == "select":
            self._mq_base = list(self.sel) if additive else []
            self._select(self._mq_base)
            self._mq0 = pos
            self._marquee = QRectF(pos, pos)
            self._mode = "marquee"
        else:  # pincel: cria uma nota e deixa esticá-la a arrastar
            self._push_undo()
            n = Note(self._snap(self.beat_of(pos.x())), self.last_len, self.pitch_of(pos.y()), "a")
            self.notes.append(n)
            self._select([n], n)
            self._orig = {id(n): (n.start, n.pitch, n.length)}
            self._mode = "resize"
            self._edited = True
            self.changed.emit()
        self._update_bars()
        self.viewport().update()

    def _erase_at(self, pos):
        """Borracha: apaga a nota debaixo do cursor (um só passo no «desfazer» por arrastar)."""
        n = self._note_at(pos)
        if n is None:
            return
        if not self._erase_pushed:
            self._push_undo()
            self._erase_pushed = True
        self._remove([n])
        self._select([s for s in self.sel if s is not n])
        self.changed.emit()
        self.viewport().update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._mode == "erase":
            self._erase_at(pos)
            return
        if self._mode == "marquee":
            self._marquee = QRectF(self._mq0, pos).normalized()
            hits = [n for n in self.notes if self._rect(n).intersects(self._marquee)
                    and not any(n is b for b in self._mq_base)]
            self._select(self._mq_base + hits)
            return
        n = self.selected
        if self._mode and n is not None and id(n) in self._orig:
            beat = self.beat_of(pos.x())
            s0, p0, l0 = self._orig[id(n)]
            if self._mode == "move":
                dstart = self._snap(beat - self._grab) - s0
                dpitch = self.pitch_of(pos.y()) - p0
                dstart = max(dstart, -min(o[0] for o in self._orig.values()))      # não sai do início
                dpitch = max(PITCH_MIN - min(o[1] for o in self._orig.values()),   # nem do teclado
                             min(PITCH_MAX - max(o[1] for o in self._orig.values()), dpitch))
                if dstart or dpitch:
                    self._commit_edit()
                for s in self.sel:
                    o = self._orig.get(id(s))
                    if o:
                        s.start, s.pitch = o[0] + dstart, o[1] + dpitch
            else:
                dl = max(self.snap, self._snap(beat - s0 + self.snap / 2)) - l0
                if dl:
                    self._commit_edit()
                for s in self.sel:
                    o = self._orig.get(id(s))
                    if o:
                        s.length = max(self.snap, o[2] + dl)
            self.viewport().update()
            self.viewChanged.emit()
        else:
            hit = self._note_at(pos)
            edge = hit is not None and pos.x() > self._rect(hit).right() - 7
            if edge:
                self.viewport().setCursor(Qt.SizeHorCursor)
            else:
                self.viewport().setCursor(Qt.CrossCursor if self.tool == "brush" and hit is None
                                          and pos.x() >= KEY_W and pos.y() >= RULER_H else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self._mode == "erase":
            self._mode, self._erase_pushed = None, False
            return
        if self._mode == "marquee":
            self._marquee = None
            self._mode = None
            self.viewport().update()
            return
        if self._mode and self.selected is not None:
            if self._mode == "resize":
                self.last_len = self.selected.length
            if self._edited:
                self.changed.emit()
            self._update_bars()
        self._mode, self._pending, self._edited = None, None, False

    def mouseDoubleClickEvent(self, e):
        n = self._note_at(e.position())
        if n:
            dlg = NoteDialog(n, self)
            if dlg.exec():
                lyric, ph, cons = dlg.values()
                if lyric:
                    self._push_undo()
                    n.lyric, n.phonemes, n.cons = lyric, ph, cons
                    self.changed.emit()
                    self.viewport().update()

    def keyPressEvent(self, e):
        k, mods = e.key(), e.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        if k in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel:
            self.delete_selected()
        elif k in (Qt.Key_Up, Qt.Key_Down) and self.sel and not ctrl:
            step = 12 if mods & Qt.ShiftModifier else 1   # Shift = uma oitava
            self.transpose(step if k == Qt.Key_Up else -step)
        elif k == Qt.Key_B and not ctrl:
            self.set_tool("brush")
        elif k == Qt.Key_V and not ctrl:
            self.set_tool("select")
        elif k == Qt.Key_E and not ctrl:
            self.set_tool("erase")
        elif k == Qt.Key_P and not ctrl:
            self.timingToggled.emit()
        elif k == Qt.Key_Escape and self.sel:
            self._select([])
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if e.modifiers() & Qt.ControlModifier:
            anchor = self.beat_of(e.position().x())
            self.beat_w = max(16.0, min(400.0, self.beat_w * (1.15 if dy > 0 else 1 / 1.15)))
            self._update_bars()
            self.horizontalScrollBar().setValue(int(anchor * self.beat_w - (e.position().x() - KEY_W)))
            self.viewChanged.emit()
        elif e.modifiers() & Qt.ShiftModifier or e.angleDelta().x():
            hb = self.horizontalScrollBar()
            hb.setValue(hb.value() - (dy or e.angleDelta().x()))
        else:
            vb = self.verticalScrollBar()
            vb.setValue(vb.value() - dy // 2)
        self.viewport().update()

    def set_playhead(self, beat: float | None):
        self.playhead = beat
        if beat is not None:
            x = self.x_of(beat)
            if x > self.viewport().width() - 40:
                hb = self.horizontalScrollBar()
                hb.setValue(hb.value() + self.viewport().width() - KEY_W - 80)
        self.viewport().update()
        self.viewChanged.emit()
