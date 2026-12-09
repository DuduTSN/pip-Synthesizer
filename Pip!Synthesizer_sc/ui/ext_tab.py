"""Página de suplementos: lista os .pipsynth da pasta ext/, ativa/desativa e gere códigos."""
from __future__ import annotations

import base64
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from core import ext
from core.i18n import tr
from ui import icons

TYPE_LABELS = {"vocal": "Voz", "theme": "Tema", "sound": "Som", "lang": "Phonemizer"}


class ExtTab(QWidget):
    """Lista, ativa e desativa os suplementos .pipsynth da pasta ext/."""

    extChanged = Signal()   # algum suplemento foi ativado ou desativado

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.infos: list[dict] = []

        self.list = QListWidget()
        self.list.setMinimumWidth(260)
        self.list.currentItemChanged.connect(self._show)

        self.image = QLabel(alignment=Qt.AlignCenter)
        self.image.setFixedSize(180, 180)
        self.image.setStyleSheet("background:rgba(128,128,150,40);border-radius:12px;")
        self.title = QLabel()
        self.title.setStyleSheet("font-size:20px;font-weight:600;")
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.btn_toggle = QPushButton(tr("Ativar"))
        self.btn_toggle.setObjectName("primary")
        self.btn_toggle.clicked.connect(self._toggle)
        self.btn_code = QPushButton(tr("Introduzir código de licença…"))
        self.btn_code.clicked.connect(self._ask_code)
        self.btn_folder = QPushButton(tr("Abrir pasta ext"))
        self.btn_folder.clicked.connect(ext.open_ext_dir)
        self.btn_refresh = QPushButton(tr("Atualizar lista"))
        self.btn_refresh.clicked.connect(lambda: self.refresh())

        right = QVBoxLayout()
        top = QHBoxLayout()
        top.addWidget(self.image)
        info = QVBoxLayout()
        info.addWidget(self.title)
        info.addWidget(self.details, 1)
        top.addLayout(info, 1)
        right.addLayout(top)
        for b in (self.btn_toggle, self.btn_code, self.btn_folder, self.btn_refresh):
            right.addWidget(b)
        hint = QLabel(tr("Coloque os ficheiros .pipsynth nesta pasta e clique em «Atualizar lista»:"))
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8a90b0;")
        path = QLabel(ext.ext_dir())
        path.setWordWrap(True)
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path.setStyleSheet("color:#8a90b0;")
        right.addWidget(hint)
        right.addWidget(path)
        right.addStretch(1)

        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(QLabel(tr("Suplementos")))
        left.addWidget(self.list)
        lay.addLayout(left)
        lay.addLayout(right, 1)
        self.refresh()

    # ---------------------------------------------------------------- lista
    def refresh(self, select: str | None = None):
        cur = select or (self.list.currentItem().data(Qt.UserRole) if self.list.currentItem() else None)
        self.infos = ext.scan()
        self.list.clear()
        for info in self.infos:
            mark = "●" if info["active"] else "○"
            if info["error"]:
                mark = "!"
            it = QListWidgetItem(f"{mark}  {info['name']}\n     {info['file']}")
            it.setData(Qt.UserRole, info["id"])
            it.setToolTip(info["description"] or info["path"])
            self.list.addItem(it)
        if not self.infos:
            empty = QListWidgetItem(tr("(pasta ext vazia — não há suplementos)"))
            empty.setFlags(Qt.NoItemFlags)
            self.list.addItem(empty)
        want = None
        for row in range(self.list.count()):
            if self.list.item(row).data(Qt.UserRole) == cur:
                want = row
                break
        if want is None and self.list.count():
            want = 0
        if want is not None:
            self.list.setCurrentRow(want)
        self._show(self.list.currentItem())

    def _current(self) -> dict | None:
        it = self.list.currentItem()
        pid = it.data(Qt.UserRole) if it else None
        for info in self.infos:
            if info["id"] == pid:
                return info
        return None

    def _show(self, item, _=None):
        info = self._current()
        if not info:
            self.title.setText(tr("Nenhum suplemento"))
            self.details.setText(tr("A pasta ext/ está vazia. Os suplementos .pipsynth que colocar "
                                   "aqui aparecem nesta lista."))
            self.image.clear()
            self.btn_toggle.setEnabled(False)
            self.btn_code.setEnabled(False)
            return
        self.title.setText(info["name"])
        kind = tr(TYPE_LABELS.get(info["type"], info["type"] or "?"))
        lines = [tr("Tipo: {kind}", kind=kind),
                 tr("Versão: {v}", v=info["version"] or "—"),
                 tr("Autor: {a}", a=info["author"] or "—"),
                 tr("Identificador: {id}", id=info["id"])]
        if info["size"]:
            lines.append(tr("Tamanho: {s}", s=f"{info['size'] / 1024 / 1024:.2f} MB"))
        if info["error"]:
            lines.append(tr("Estado: {e}", e=info["error"]))
        else:
            state = tr("Ativo") if info["active"] else tr("Inativo")
            if info["signature_ok"]:
                state += " · " + tr("assinatura válida")
            if info["code_required"]:
                state += " · " + (tr("licença válida") if info["licensed"]
                                  else tr("falta o código de licença"))
            lines.append(tr("Estado: {s}", s=state))
        if info["description"]:
            lines.append("")
            lines.append(info["description"])
        lines.append("")
        lines.append(info["path"])
        self.details.setText("\n".join(lines))
        self.btn_toggle.setEnabled(not info["error"] and (info["signature_ok"]
                                                          and (not info["code_required"]
                                                               or info["licensed"])))
        self.btn_toggle.setText(tr("Desativar") if info["active"] else tr("Ativar"))
        self.btn_code.setEnabled(bool(info["code_required"]))
        self._set_image(info.get("image") or "")

    def _set_image(self, b64: str):
        if not b64:
            self.image.clear()
            self.image.setText(tr("sem imagem"))
            return
        try:
            img = QImage.fromData(base64.b64decode(b64))
        except Exception:  # noqa: BLE001
            img = QImage()
        if img.isNull():
            self.image.clear()
            self.image.setText(tr("sem imagem"))
            return
        self.image.setText("")
        self.image.setPixmap(QPixmap.fromImage(img).scaled(
            self.image.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ---------------------------------------------------------------- ações
    def _toggle(self):
        info = self._current()
        if not info:
            return
        fn = ext.deactivate if info["active"] else ext.activate
        msg = fn(info["id"])
        if msg:
            QMessageBox.warning(self, tr("Suplementos"), msg)
        self.refresh(info["id"])
        self.extChanged.emit()

    def _ask_code(self):
        info = self._current()
        if not info:
            return
        code, ok = QInputDialog.getText(self, tr("Código de licença"),
                                        tr("Código de licença de «{name}»:", name=info["name"]))
        if not ok:
            return
        if ext.set_license(info["id"], code):
            self.refresh(info["id"])
            self.extChanged.emit()
            QMessageBox.information(self, tr("Código de licença"),
                                    tr("Código aceite. Já pode ativar o suplemento."))
        else:
            QMessageBox.warning(self, tr("Código de licença"),
                                tr("Código inválido para este suplemento."))
