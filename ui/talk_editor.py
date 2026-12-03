"""Editor de frases para faixas TALK VOICE.

Substitui o piano roll quando a faixa atual é de fala.
Permite editar texto, pausas, velocidade, pitch e ênfase de cada frase.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QDoubleSpinBox, QScrollArea, QFrame, QSizePolicy, QToolButton, QMessageBox,
)

from core.i18n import tr
from core.project import Phrase, Track


class PhraseRow(QFrame):
    """Uma linha do editor de frases."""

    changed = Signal()
    remove_requested = Signal(object)   # self

    def __init__(self, phrase: Phrase, index: int, parent=None):
        super().__init__(parent)
        self.setObjectName("phraseRow")
        self.phrase = phrase
        self.index = index

        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet(
            "#phraseRow { background: rgba(255,255,255,0.04); border-radius: 10px; "
            "padding: 6px; margin: 2px 0; }"
        )

        # Número
        self.num = QLabel(f"{index + 1}.")
        self.num.setFixedWidth(28)
        self.num.setAlignment(Qt.AlignCenter)
        self.num.setStyleSheet("font-weight: 600; color: #888;")

        # Texto
        self.text = QLineEdit(phrase.text)
        self.text.setPlaceholderText(tr("Escreve a frase…"))
        self.text.textChanged.connect(self._on_text)

        # Controles
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.4, 2.5)
        self.speed.setSingleStep(0.05)
        self.speed.setValue(phrase.speed)
        self.speed.setPrefix(tr("Vel "))
        self.speed.setToolTip(tr("Velocidade da fala (1.0 = normal)"))
        self.speed.valueChanged.connect(self._on_speed)

        self.pause = QDoubleSpinBox()
        self.pause.setRange(0.0, 5.0)
        self.pause.setSingleStep(0.05)
        self.pause.setValue(phrase.pause_after)
        self.pause.setSuffix(" s")
        self.pause.setPrefix(tr("Pausa "))
        self.pause.setToolTip(tr("Pausa depois desta frase"))
        self.pause.valueChanged.connect(self._on_pause)

        self.pitch = QDoubleSpinBox()
        self.pitch.setRange(-12.0, 12.0)
        self.pitch.setSingleStep(0.5)
        self.pitch.setValue(phrase.pitch)
        self.pitch.setPrefix(tr("Afinação "))
        self.pitch.setSuffix(" st")
        self.pitch.setToolTip(tr("Deslocamento de afinação em semitons"))
        self.pitch.valueChanged.connect(self._on_pitch)

        self.emphasis = QDoubleSpinBox()
        self.emphasis.setRange(0.0, 1.0)
        self.emphasis.setSingleStep(0.1)
        self.emphasis.setValue(phrase.emphasis)
        self.emphasis.setPrefix(tr("Ênfase "))
        self.emphasis.setToolTip(tr("Ênfase / energia da frase (0–1)"))
        self.emphasis.valueChanged.connect(self._on_emphasis)

        # Botão remover
        self.btn_remove = QToolButton()
        self.btn_remove.setText("✕")
        self.btn_remove.setToolTip(tr("Remover frase"))
        self.btn_remove.clicked.connect(lambda: self.remove_requested.emit(self))

        # Layout
        top = QHBoxLayout()
        top.setContentsMargins(4, 4, 4, 2)
        top.setSpacing(8)
        top.addWidget(self.num)
        top.addWidget(self.text, 1)
        top.addWidget(self.btn_remove)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(32, 0, 4, 4)
        bottom.setSpacing(10)
        bottom.addWidget(self.speed)
        bottom.addWidget(self.pause)
        bottom.addWidget(self.pitch)
        bottom.addWidget(self.emphasis)
        bottom.addStretch()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addLayout(top)
        lay.addLayout(bottom)

    def _on_text(self, t: str):
        self.phrase.text = t
        self.changed.emit()

    def _on_speed(self, v: float):
        self.phrase.speed = v
        self.changed.emit()

    def _on_pause(self, v: float):
        self.phrase.pause_after = v
        self.changed.emit()

    def _on_pitch(self, v: float):
        self.phrase.pitch = v
        self.changed.emit()

    def _on_emphasis(self, v: float):
        self.phrase.emphasis = v
        self.changed.emit()

    def set_index(self, i: int):
        self.index = i
        self.num.setText(f"{i + 1}.")


class TalkEditor(QWidget):
    """Editor completo de frases para uma faixa TALK."""

    changed = Signal()
    playRequested = Signal()
    sequenceRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.track: Track | None = None
        self._rows: list[PhraseRow] = []

        # Cabeçalho
        self.title = QLabel(tr("Editor de frases — Fala"))
        self.title.setStyleSheet("font-size: 15px; font-weight: 600; margin-bottom: 4px;")

        self.hint = QLabel(tr(
            "Cada linha é uma frase. Ajusta velocidade, pausa, afinação e ênfase. "
            "O motor PSOLA usa o voicebank da faixa. "
            "Escreve em romaji separado por espaços (ex.: «o la mu n do») para voicebanks japoneses."
        ))
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #999; margin-bottom: 8px;")

        # Botões de ação
        self.btn_add = QPushButton(tr("+ Adicionar frase"))
        self.btn_add.clicked.connect(self._add_phrase)

        self.btn_clear = QPushButton(tr("Limpar tudo"))
        self.btn_clear.clicked.connect(self._clear)

        self.btn_seq = QPushButton(tr("Gerar sequência"))
        self.btn_seq.setToolTip(tr("Converte as frases em notas na faixa (como no canto), para veres a sequência no arranjo"))
        self.btn_seq.clicked.connect(self.sequenceRequested.emit)

        self.btn_play = QPushButton(tr("▶ Ouvir / Renderizar"))
        self.btn_play.setToolTip(tr("Sintetiza as frases com PSOLA e reproduz (também podes usar a barra de transporte ou Espaço)"))
        self.btn_play.setStyleSheet(
            "QPushButton { font-weight: 600; padding: 8px 14px; border-radius: 8px; "
            "background: rgba(76,201,240,0.2); }"
            "QPushButton:hover { background: rgba(76,201,240,0.35); }"
        )
        self.btn_play.clicked.connect(self.playRequested.emit)

        actions = QHBoxLayout()
        actions.addWidget(self.btn_add)
        actions.addWidget(self.btn_clear)
        actions.addWidget(self.btn_seq)
        actions.addStretch()
        actions.addWidget(self.btn_play)

        # Área de scroll com as frases
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)

        self.container = QWidget()
        self.rows_lay = QVBoxLayout(self.container)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(6)
        self.rows_lay.addStretch()
        self.scroll.setWidget(self.container)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(6)
        lay.addWidget(self.title)
        lay.addWidget(self.hint)
        lay.addLayout(actions)
        lay.addWidget(self.scroll, 1)

    def set_track(self, track: Track | None):
        self.track = track
        self._rebuild()

    def _rebuild(self):
        # Limpar linhas antigas
        for row in self._rows:
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

        if self.track is None or self.track.track_type != "talk":
            return

        if not self.track.phrases:
            self.track.phrases.append(Phrase(text=""))

        for i, phrase in enumerate(self.track.phrases):
            row = PhraseRow(phrase, i)
            row.changed.connect(self.changed.emit)
            row.remove_requested.connect(self._remove_row)
            self.rows_lay.insertWidget(self.rows_lay.count() - 1, row)
            self._rows.append(row)

    def _add_phrase(self):
        if self.track is None:
            return
        self.track.phrases.append(Phrase(text=""))
        self._rebuild()
        self.changed.emit()

    def _remove_row(self, row: PhraseRow):
        if self.track is None:
            return
        if len(self.track.phrases) <= 1:
            # Não deixa ficar sem nenhuma frase
            row.phrase.text = ""
            row.text.setText("")
            self.changed.emit()
            return
        idx = row.index
        if 0 <= idx < len(self.track.phrases):
            del self.track.phrases[idx]
            self._rebuild()
            self.changed.emit()

    def _clear(self):
        if self.track is None:
            return
        r = QMessageBox.question(
            self, tr("Limpar frases"),
            tr("Apagar todas as frases desta faixa?"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if r == QMessageBox.Yes:
            self.track.phrases = [Phrase(text="")]
            self._rebuild()
            self.changed.emit()
