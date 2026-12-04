"""Barra de transporte à Vocaloid: botões, visor LCD (tempo, compasso, BPM, snap) e retrato."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from core.i18n import tr
from ui import branding, icons, theme

SNAPS = [("1/1", 4.0), ("1/2", 2.0), ("1/4", 1.0), ("1/8", 0.5), ("1/16", 0.25), ("1/32", 0.125)]


class Portrait(QWidget):
    """Retrato do cantor da faixa atual (cantos arredondados).

    - fit=True: mostra a imagem inteira (sem cortar); fit=False: cobre o retângulo.
    - bg=True: com imagem transparente (PNG), por trás um retângulo com a cor do tema.
    - set_opacity(0..100): translucidez (usada só no retrato sobre o piano roll)."""

    def __init__(self, w: int = 112, h: int = 92, radius: float = 14.0, fit: bool = False,
                 parent=None, fixed: bool = True, bg: bool = False):
        super().__init__(parent)
        if fixed:
            self.setFixedSize(w, h)
        else:
            self.resize(w, h)
        self._radius, self._fit, self._bg = radius, fit, bg
        self._pm: QPixmap | None = None
        self._alpha = False
        self._opacity = 1.0
        theme.bus.changed.connect(self._theme)

    def _theme(self):
        self.update()   # o fundo (cor do tema) pode mudar mesmo com a imagem carregada

    def set_image(self, data: bytes | None):
        pm = QPixmap()
        ok = bool(data) and pm.loadFromData(data)
        self._pm = pm if ok else None
        self._alpha = bool(ok and pm.hasAlphaChannel())
        self.update()

    def set_opacity(self, pct) -> None:
        v = min(100, max(0, int(pct)))
        if abs(v / 100.0 - self._opacity) > 1e-6:
            self._opacity = v / 100.0
            self.update()

    def _render_pixmap(self) -> QPixmap:
        """Imagem escalada para o tamanho do widget, em píxeis reais do ecrã (nítida em ecrãs de alta densidade)."""
        src = self._pm or branding.placeholder(min(self.width(), self.height()))
        dpr = self.devicePixelRatioF() or 1.0
        tw = max(1, round(self.width() * dpr))
        th = max(1, round(self.height() * dpr))
        mode = Qt.KeepAspectRatio if self._fit else Qt.KeepAspectRatioByExpanding
        pm = src.scaled(tw, th, mode, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        return pm

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setOpacity(self._opacity)
        pm = self._render_pixmap()
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), self._radius, self._radius)
        if self._bg and self._pm is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.current().panel)
            p.drawPath(path)
        p.setClipPath(path)
        dpr = pm.devicePixelRatio() or 1.0
        p.drawPixmap(QPointF((self.width() - pm.width() / dpr) / 2,
                             (self.height() - pm.height() / dpr) / 2), pm)


class BpmEdit(QLineEdit):
    """Campo de BPM: escreve-se o valor e prime-se Enter; roda do rato e setas ↑/↓ mudam 1 BPM."""
    valueChanged = Signal(float)
    MIN, MAX = 30.0, 300.0

    def __init__(self, value: float = 120.0, parent=None):
        super().__init__(parent)
        self.setObjectName("bpm")
        self._v = value
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumWidth(110)
        self.setText(self._fmt(value))
        self.editingFinished.connect(self._commit)

    @staticmethod
    def _fmt(v: float) -> str:
        return f"{v:.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v)}"

    def value(self) -> float:
        return self._v

    def setValue(self, v: float):
        v = round(min(self.MAX, max(self.MIN, float(v))), 2)
        self.setText(self._fmt(v))
        if v != self._v:
            self._v = v
            self.valueChanged.emit(v)

    def _commit(self):
        try:
            v = float(self.text().strip().replace(",", "."))
        except ValueError:
            v = self._v
        self.setValue(v)
        self.setText(self._fmt(self._v))  # normaliza (também quando o valor não mudou)

    def _step(self, d: float):
        self.setValue(self._v + d)

    def wheelEvent(self, e):
        self._step(1.0 if e.angleDelta().y() > 0 else -1.0)
        e.accept()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Down):
            self._step(1.0 if e.key() == Qt.Key_Up else -1.0)
            e.accept()
            return
        super().keyPressEvent(e)


class TransportBar(QFrame):
    play = Signal()
    stop = Signal()
    rewind = Signal()
    tempoChanged = Signal(float)
    snapChanged = Signal(float)
    signatureChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("transport")
        self.b_rew = QPushButton()
        self.b_play = QPushButton()
        self.b_stop = QPushButton()
        for b, icon, tip, sig in ((self.b_rew, "rewind", tr("Voltar ao início"), self.rewind),
                                  (self.b_play, "play", tr("Reproduzir / parar (Espaço)"), self.play),
                                  (self.b_stop, "stop", tr("Parar"), self.stop)):
            b.setObjectName("tbtn")
            b.setToolTip(tip)
            b.setIconSize(QSize(20, 20))
            icons.bind(b, icon, active="#ffffff", size=20)
            b.clicked.connect(sig.emit)

        self.time = QLabel("00:00.000")
        self.bar = QLabel("001:01")
        self.tempo = BpmEdit(120.0)
        self.tempo.setToolTip(tr("BPM: escreve um valor (30–300) e prime Enter, ou usa a roda do rato / setas"))
        self.tempo.valueChanged.connect(self.tempoChanged.emit)
        self.sig = QComboBox()
        for n in range(2, 8):
            self.sig.addItem(f"{n}/4", n)
        self.sig.setCurrentIndex(2)
        self.sig.currentIndexChanged.connect(lambda _: self.signatureChanged.emit(self.sig.currentData()))
        self.snap = QComboBox()
        for label, v in SNAPS:
            self.snap.addItem(label, v)
        self.snap.setCurrentIndex(2)
        self.snap.currentIndexChanged.connect(lambda _: self.snapChanged.emit(self.snap.currentData()))

        lcd = QFrame()
        lcd.setObjectName("lcd")
        ll = QHBoxLayout(lcd)
        ll.setContentsMargins(14, 6, 14, 6)
        ll.setSpacing(18)
        for cap, w in ((tr("TEMPO"), self.time), (tr("COMPASSO"), self.bar), ("BPM", self.tempo),
                       (tr("FÓRMULA"), self.sig), ("SNAP", self.snap)):
            col = QVBoxLayout()
            col.setSpacing(0)
            c = QLabel(cap)
            c.setObjectName("cap")
            col.addWidget(c)
            col.addWidget(w)
            ll.addLayout(col)

        self.engine_box = QFrame()
        self.engine_box.setObjectName("enginebox")
        el = QVBoxLayout(self.engine_box)
        el.setContentsMargins(14, 6, 14, 6)
        el.setSpacing(2)
        self.engine_lbl, self.version_lbl = QLabel(), QLabel()
        el.addWidget(self.engine_lbl)
        el.addWidget(self.version_lbl)
        self.tools_lay = QHBoxLayout()          # o editor põe aqui as ferramentas (pincel, borracha, selecionar…)
        self.tools_lay.setSpacing(6)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)
        for b in (self.b_rew, self.b_play, self.b_stop):
            lay.addWidget(b)
        lay.addSpacing(12)
        lay.addWidget(lcd)
        lay.addWidget(self.engine_box)
        lay.addSpacing(10)
        lay.addLayout(self.tools_lay)
        lay.addStretch(1)

    # ---- API
    def set_time(self, sec: float, beat: float, bpb: int):
        sec = max(0.0, sec)
        self.time.setText(f"{int(sec // 60):02d}:{sec % 60:06.3f}")
        self.bar.setText(f"{int(beat // bpb) + 1:03d}:{int(beat % bpb) + 1:02d}")

    def set_tempo(self, v: float):
        self.tempo.blockSignals(True)
        self.tempo.setValue(v)
        self.tempo.blockSignals(False)

    def set_signature(self, n: int):
        i = self.sig.findData(n)
        self.sig.blockSignals(True)
        self.sig.setCurrentIndex(i if i >= 0 else 2)
        self.sig.blockSignals(False)

    def set_engine(self, name: str, version: str):
        self.engine_lbl.setText(tr("Motor: {e}", e=name))
        self.version_lbl.setText(tr("Versão: {v}", v=version))
