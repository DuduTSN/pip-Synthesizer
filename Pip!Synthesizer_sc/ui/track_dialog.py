"""Propriedades de uma faixa: nome, cor, cantor, volume e pan."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QVBoxLayout)

from core.i18n import tr


class TrackDialog(QDialog):
    def __init__(self, track, library, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Propriedades da faixa"))
        self.setMinimumWidth(380)
        self.color = track.color
        self.name = QLineEdit(track.name)
        self.btn_color = QPushButton("  ")
        self.btn_color.clicked.connect(self._pick)
        self._paint_color()
        self.singer = QComboBox()
        self.singer.addItem(tr("(nenhum)"), ("", ""))
        paths = list(library.paths)
        if track.singer_path and track.singer_path not in paths:
            paths.append(track.singer_path)
        for p in paths:
            try:
                name = library.info(p)["name"]
            except Exception:  # noqa: BLE001
                name = track.singer_name or p
            self.singer.addItem(name, (p, name))
        i = self.singer.findData((track.singer_path, track.singer_name))
        if i < 0 and track.singer_path:
            for k in range(self.singer.count()):
                if self.singer.itemData(k)[0] == track.singer_path:
                    i = k
        self.singer.setCurrentIndex(max(i, 0))
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 150)
        self.vol.setValue(int(track.volume * 100))
        self.vol_l = QLabel()
        self.pan = QSlider(Qt.Horizontal)
        self.pan.setRange(-100, 100)
        self.pan.setValue(int(track.pan * 100))
        self.pan_l = QLabel()
        self.gender = QSlider(Qt.Horizontal)
        self.gender.setRange(-12, 12)
        self.gender.setValue(int(round(getattr(track, "gender", 0.0))))
        self.gender.setToolTip(tr("Tom da voz em semitons: grave (−) ou agudo (+), sem desafinar. "
                                  "Muda o timbre nos motores WORLD, DiffSinger e no resampler externo "
                                  "(flag g); não tem efeito em PSOLA, HTS e NNSVS."))
        self.gender_l = QLabel()
        self.vol.valueChanged.connect(self._labels)
        self.pan.valueChanged.connect(self._labels)
        self.gender.valueChanged.connect(self._labels)
        self._labels()

        form = QFormLayout()
        form.addRow(tr("Nome:"), self.name)
        ttype = getattr(track, "track_type", "song")
        type_lbl = QLabel(tr("Fala") if ttype == "talk" else tr("Canto"))
        type_lbl.setStyleSheet("font-weight: 600;")
        form.addRow(tr("Tipo:"), type_lbl)
        form.addRow(tr("Cor:"), self.btn_color)
        form.addRow(tr("Cantor:"), self.singer)
        row = QHBoxLayout()
        row.addWidget(self.vol, 1)
        row.addWidget(self.vol_l)
        form.addRow(tr("Volume:"), row)
        row = QHBoxLayout()
        row.addWidget(self.pan, 1)
        row.addWidget(self.pan_l)
        form.addRow(tr("Pan:"), row)
        row = QHBoxLayout()
        row.addWidget(self.gender, 1)
        row.addWidget(self.gender_l)
        form.addRow(tr("Género:"), row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(bb)

    def _paint_color(self):
        self.btn_color.setStyleSheet(f"background:{self.color}; border-radius:8px; min-height:22px;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self, tr("Cor da faixa"))
        if c.isValid():
            self.color = c.name()
            self._paint_color()

    def _labels(self):
        self.vol_l.setText(f"{self.vol.value()}%")
        v = self.pan.value()
        self.pan_l.setText(tr("centro") if v == 0 else f"{tr('E') if v < 0 else tr('D')} {abs(v)}")
        g = self.gender.value()
        self.gender_l.setText(tr("Normal") if g == 0 else
                              f"{tr('Grave') if g < 0 else tr('Agudo')} {abs(g)}")

    def apply(self, track):
        track.name = self.name.text().strip() or track.name
        track.color = self.color
        track.singer_path, track.singer_name = self.singer.currentData()
        track.volume = self.vol.value() / 100.0
        track.pan = self.pan.value() / 100.0
        track.gender = float(self.gender.value())
