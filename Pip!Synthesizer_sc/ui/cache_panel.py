"""Painel da cache de renderização: tamanho, abrir pasta e limpar."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from core import cache
from core.i18n import tr


def open_cache_folder():
    os.makedirs(cache.CACHE_DIR, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(cache.CACHE_DIR))


def clear_cache(parent=None, ask: bool = True) -> bool:
    if ask and QMessageBox.question(parent, tr("Limpar cache"),
                                    tr("Apagar todas as notas guardadas em cache? A próxima reprodução "
                                       "vai renderizar tudo outra vez.")) != QMessageBox.Yes:
        return False
    cache.clear()
    return True


class CachePanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.info = QLabel()
        self.info.setStyleSheet("color:#9aa0b0;")
        self.info.setWordWrap(True)
        b_open = QPushButton(tr("Abrir pasta da cache"))
        b_open.clicked.connect(open_cache_folder)
        b_clear = QPushButton(tr("Limpar cache"))
        b_clear.clicked.connect(self._clear)
        row = QHBoxLayout()
        row.addWidget(b_open)
        row.addWidget(b_clear)
        row.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.info)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        self.info.setText(tr("Cache: {n} notas • {size}  ({path})",
                             n=cache.count(), size=cache.human(cache.size_bytes()), path=cache.CACHE_DIR))

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def _clear(self):
        if clear_cache(self):
            self.refresh()
