"""Diálogo simples para escolher o tipo da faixa inicial (SONG ou TALK)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QPushButton,
                               QVBoxLayout, QHBoxLayout, QWidget)

from core.i18n import tr


class TrackTypeDialog(QDialog):
    """Pergunta se a faixa automática do novo projeto é SONG VOICE ou TALK VOICE."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Novo projeto"))
        self.setMinimumWidth(420)
        self._choice = "song"

        title = QLabel(tr("Que tipo de faixa queres criar?"))
        title.setStyleSheet("font-size: 16px; font-weight: 600;")
        title.setAlignment(Qt.AlignCenter)

        subtitle = QLabel(tr(
            "Podes adicionar mais faixas depois.\n"
            "Canto usa o piano roll. Fala usa o editor de frases."
        ))
        subtitle.setWordWrap(True)
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setStyleSheet("color: #aaa; margin-bottom: 12px;")

        self.btn_song = QPushButton(tr("Canto\nPiano roll"))
        self.btn_talk = QPushButton(tr("Fala\nEditor de frases"))

        for b in (self.btn_song, self.btn_talk):
            b.setMinimumHeight(72)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setStyleSheet(
                "QPushButton { font-size: 14px; border-radius: 12px; padding: 12px; }"
                "QPushButton:checked { border: 2px solid #4cc9f0; background: rgba(76,201,240,0.15); }"
            )

        self.btn_song.setChecked(True)
        self.btn_song.clicked.connect(lambda: self._set("song"))
        self.btn_talk.clicked.connect(lambda: self._set("talk"))

        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self.btn_song)
        row.addWidget(self.btn_talk)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.setSpacing(16)
        lay.addWidget(title)
        lay.addWidget(subtitle)
        lay.addLayout(row)
        lay.addWidget(bb)

    def _set(self, value: str):
        self._choice = value

    def selected_type(self) -> str:
        return self._choice
