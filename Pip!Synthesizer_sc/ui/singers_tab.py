"""Janela de cantores: «our Singers» (pré-instalados) e «Your Singers» (instalados por terceiros),
painel Information à direita e botão Add Singer em baixo à esquerda.

Importar pastas de voicebank (UTAU, DiffSinger) / .chrvoice, exportar encriptado, escolher cantor.
"""
from __future__ import annotations

import base64
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget, QApplication, QProgressDialog)

from core import crypto
from core.i18n import tr
from core.library import Library, bundled_voice_paths
from ui import icons, theme
from ui.worker import Worker
from ui.widgets import DashedLine, TextureButton

# Voicebanks incluídos com o programa (pasta voices/) → «our Singers».
BUNDLED = {os.path.normcase(os.path.abspath(p)) for p in bundled_voice_paths()}

MINI_H = 46


class SingersTab(QWidget):
    singerChosen = Signal(str)  # caminho
    portraitChanged = Signal()

    def __init__(self, library: Library, parent=None, use_label: str | None = None):
        super().__init__(parent)
        self.setObjectName("page")
        self.lib = library
        self._workers = []
        self._img_busy: set[str] = set()   # .chrvoice cuja imagem está a ser extraída

        # ---------------------------------------------------------- listas
        self.list_our = self._make_list()
        self.list_our.setMinimumHeight(104)
        self.list_our.setMaximumHeight(230)
        self.list_your = self._make_list()
        self.list_your.setMinimumHeight(120)
        self._active = self.list_our

        # -------------------------------------------------- painel direito
        self.image = QLabel(alignment=Qt.AlignCenter)
        self.image.setFixedSize(220, 220)
        self.image.setStyleSheet("background:rgba(128,128,150,40);border-radius:12px;")
        self.title = QLabel(); self.title.setStyleSheet("font-size:20px;font-weight:600;")
        self.details = QLabel(); self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)

        b_use = QPushButton(use_label or tr("Usar este cantor")); b_use.setObjectName("primary")
        b_use.clicked.connect(self._use)
        b_imp = QPushButton(tr("Importar cantor…")); b_imp.setObjectName("primary")
        b_imp.clicked.connect(self._import_any)
        b_dir = QPushButton(tr("Importar pasta…")); b_dir.clicked.connect(self._import_dir)
        b_exp = QPushButton(tr("Encriptar pasta → .chrvoice…")); b_exp.clicked.connect(self._export)
        b_img = QPushButton(tr("Definir imagem do personagem…")); b_img.clicked.connect(self._set_image)
        b_noimg = QPushButton(tr("Remover imagem escolhida")); b_noimg.clicked.connect(self._clear_image)
        b_del = QPushButton(tr("Remover da lista")); b_del.clicked.connect(self._remove)

        b_add = TextureButton(tr("Adicionar cantor"), height=MINI_H, font_size=15, width=210)
        b_add.clicked.connect(self._import_any)

        # --------------------------------------------------------- esquerda
        left = QVBoxLayout()
        left.setContentsMargins(26, 22, 18, 18)
        left.setSpacing(8)
        head = QLabel(tr("Cantores"))
        head.setObjectName("pageHeading")
        left.addWidget(head)
        left.addWidget(DashedLine())
        lbl_our = QLabel(tr("Os nossos cantores"))
        lbl_our.setObjectName("sectionTitle")
        left.addWidget(lbl_our)
        left.addWidget(self.list_our)
        left.addWidget(DashedLine())
        lbl_your = QLabel(tr("Os teus cantores"))
        lbl_your.setObjectName("sectionTitle")
        left.addWidget(lbl_your)
        left.addWidget(self.list_your, 1)
        left.addSpacing(8)
        left.addWidget(b_add, 0, Qt.AlignLeft)
        left_box = QWidget()
        left_box.setFixedWidth(344)
        left_box.setLayout(left)

        # ---------------------------------------------------------- direita
        right = QVBoxLayout()
        right.setContentsMargins(24, 22, 30, 18)
        right.setSpacing(10)
        hdr = QLabel(tr("Informação"))
        hdr.setObjectName("infoHeading")
        right.addWidget(hdr)
        right.addWidget(DashedLine())
        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(self.image)
        info = QVBoxLayout()
        info.setSpacing(6)
        info.addWidget(self.title)
        info.addWidget(self.details, 1)
        top.addLayout(info, 1)
        right.addLayout(top)
        for row_btns in ((b_use, b_imp), (b_dir, b_img, b_noimg), (b_exp, b_del)):
            r = QHBoxLayout()
            r.setSpacing(8)
            for b in row_btns:
                r.addWidget(b)
            r.addStretch(1)
            right.addLayout(r)
        right.addStretch(1)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(left_box)
        lay.addLayout(right, 1)
        self.refresh()
        theme.bus.changed.connect(self._theme_changed)

    def _make_list(self) -> QListWidget:
        lst = QListWidget()
        lst.currentItemChanged.connect(self._on_current)
        lst.itemDoubleClicked.connect(lambda _: self._use())
        return lst

    def _on_current(self, item, _prev=None):
        if item is not None and self.sender() is not None:
            self._active = self.sender()
            self._show(item)

    def _theme_changed(self):
        info = self._current()
        self.refresh(info["path"] if info else None)

    # --------------------------------------------------------------- lista
    def refresh(self, select: str | None = None):
        want = os.path.normcase(os.path.abspath(select)) if select else None
        for lst in (self.list_our, self.list_your):
            lst.blockSignals(True)
            lst.clear()

        target, chosen = None, None
        for path in self.lib.paths:
            try:
                info = self.lib.info(path)
            except Exception:  # noqa: BLE001
                info = {"name": os.path.basename(path), "encrypted": False, "protected": False,
                        "author": "", "description": tr("(não foi possível ler)"), "path": path}
            ours = os.path.normcase(os.path.abspath(path)) in BUNDLED
            lst = self.list_our if ours else self.list_your
            it = QListWidgetItem(info["name"])
            if info["protected"] or info["encrypted"]:  # cadeado fechado = palavra-passe; aberto = chave embutida
                it.setIcon(icons.make("lock" if info["protected"] else "lock_open",
                                      theme.current().dim, size=16))
            it.setData(Qt.UserRole, info)
            lst.addItem(it)
            if want and want == os.path.normcase(os.path.abspath(path)):
                target, chosen = lst, it

        for lst in (self.list_our, self.list_your):
            lst.blockSignals(False)

        if chosen is None:                       # sem seleção pedida: fica no primeiro cantor
            for lst in (self.list_our, self.list_your):
                if lst.count():
                    target, chosen = lst, lst.item(0)
                    break

        if chosen is not None and target is not None:
            self._active = target
            target.setCurrentItem(chosen)
            self._show(chosen)
        else:
            self._active = self.list_our
            self._show(None)

    def _selected_item(self):
        it = self._active.currentItem() if self._active is not None else None
        if it is None:
            for lst in (self.list_our, self.list_your):
                if lst.currentItem():
                    it = lst.currentItem()
                    break
        return it

    def _current(self):
        it = self._selected_item()
        return it.data(Qt.UserRole) if it else None

    def _show(self, item, _=None):
        self.image.clear()
        if not item:
            self.title.setText(tr("Nenhum cantor")); self.details.setText(
                tr("Importar cantor… aceita .chrvoice, .zip (UTAU), pasta, ou .tsvoice/.htsvoice.\n"
                   "Para cantar usa bancos UTAU / .chrvoice (amostras)."))
            return
        info = item.data(Qt.UserRole)
        self.title.setText(info["name"])
        kind = (tr("Encriptado com palavra-passe") if info["protected"] else
                tr("Encriptado (.chrvoice)") if info["encrypted"] else
                tr("LeapSinger (ONNX)") if info.get("leapsinger") else tr("DiffSinger (ONNX, experimental)") if info.get("diffsinger") else ("NNSVS / ENUNU" if info.get("nnsvs") else tr("Pasta aberta")))
        if info.get("variance"):
            names = {"dur": tr("duração"), "pitch": tr("pitch"), "var": tr("parâmetros")}
            kind += " + " + tr("variância ({k})", k=", ".join(names[k] for k in info["variance"]))
        origin = tr("Pré-instalado") if os.path.normcase(os.path.abspath(info["path"])) in BUNDLED \
            else tr("Instalado por terceiros")
        self.details.setText(tr("Origem: {origin}\nAutor: {author}\nTipo: {kind}\n{desc}\n\n{path}",
                                origin=origin, author=info["author"] or "—", kind=kind,
                                desc=info["description"], path=info["path"]))
        data = self.lib.image(info["path"])
        pm = QPixmap()
        if data and pm.loadFromData(data):
            self.image.setPixmap(pm.scaled(220, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            return
        if info["protected"]:                  # com palavra-passe: só há imagem depois de o cantor ser aberto
            self.image.setPixmap(icons.pixmap("lock", 64, theme.current().dim))
        elif info["encrypted"]:                # chave embutida: tira a imagem do ficheiro em segundo plano
            self.image.setText(tr("a carregar imagem…"))
            self._load_image(info["path"])
        else:
            self.image.setText(tr("sem imagem"))

    def _load_image(self, path: str):
        if path in self._img_busy:
            return
        self._img_busy.add(path)
        w = Worker(self.lib.extract_image, path, parent=self)
        self._workers.append(w)

        def done(data):
            self._img_busy.discard(path)
            if w in self._workers:
                self._workers.remove(w)
            info = self._current()
            if info and info["path"] == path:   # ainda é o cantor selecionado
                self._show(self._selected_item())

        def fail(_msg):
            self._img_busy.discard(path)
            if w in self._workers:
                self._workers.remove(w)
            info = self._current()
            if info and info["path"] == path:
                self.image.setText(tr("sem imagem"))
        w.done.connect(done)
        w.failed.connect(fail)
        w.start()

    def _set_image(self):
        info = self._current()
        if not info:
            return
        f, _ = QFileDialog.getOpenFileName(self, tr("Imagem do personagem"), "",
                                           tr("Imagens") + " (*.png *.jpg *.jpeg *.bmp *.webp *.gif)")
        if f:
            self.lib.set_portrait(info["path"], f)
            self._show(self._selected_item())
            self.portraitChanged.emit()

    def _clear_image(self):
        info = self._current()
        if info:
            self.lib.set_portrait(info["path"], None)
            self._show(self._selected_item())
            self.portraitChanged.emit()

    # ---------------------------------------------------------------- ações
    def _use(self):
        info = self._current()
        if info:
            self.singerChosen.emit(info["path"])

    def _import_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("Pasta do voicebank"))
        if d:
            self.lib.add(d)
            self.refresh(d)

    def _import_any(self):
        """Um só diálogo: .chrvoice, .tsvoice, .htsvoice, .zip (UTAU) ou pasta via filtro."""
        f, _ = QFileDialog.getOpenFileName(
            self,
            tr("Importar cantor"),
            "",
            tr("Cantores (*.chrvoice *.tsvoice *.htsvoice *.zip);;"
               "ChrVoice (*.chrvoice);;TSVoice / HTS (*.tsvoice *.htsvoice);;"
               "ZIP UTAU (*.zip);;Todos (*.*)"),
        )
        if not f:
            return
        low = f.lower()
        try:
            if low.endswith(".zip"):
                path = self._import_zip(f)
            else:
                path = f
                self.lib.add(path)
            self.refresh(path)
            # Aviso claro se for HTS_SVSS / .tsvoice (não sintetiza no motor UTAU)
            if low.endswith(".tsvoice") or low.endswith(".htsvoice"):
                QMessageBox.information(
                    self,
                    tr("Voice HTS"),
                    tr("O ficheiro foi adicionado à lista.\n\n"
                       "Nota: .tsvoice / .htsvoice são modelos HTS paramétricos. "
                       "O motor deste programa sintetiza voicebanks UTAU (.chrvoice / pasta com wavs), "
                       "DiffSinger e NNSVS.\n\n"
                       "O modelo f803 (HTS_SVSS) não é compatível com a síntese atual. "
                       "Usa um banco UTAU ou .chrvoice para cantar."),
                )
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, tr("Erro ao importar"), str(e))

    def _import_zip(self, zip_path: str) -> str:
        """Extrai um .zip de voicebank UTAU para a pasta da biblioteca e devolve o caminho."""
        import shutil
        import tempfile
        import zipfile
        from core.library import DATA_DIR

        dest_root = os.path.join(DATA_DIR, "imported")
        os.makedirs(dest_root, exist_ok=True)
        base = os.path.splitext(os.path.basename(zip_path))[0]
        dest = os.path.join(dest_root, base)
        # se já existe, acrescenta sufixo
        n = 1
        while os.path.exists(dest):
            dest = os.path.join(dest_root, f"{base}_{n}")
            n += 1

        with tempfile.TemporaryDirectory() as td:
            with zipfile.ZipFile(zip_path, "r") as z:
                z.extractall(td)
            # se o zip tem uma única pasta na raiz, usa essa; senão usa td inteira
            entries = [e for e in os.listdir(td) if not e.startswith(".")]
            src = os.path.join(td, entries[0]) if len(entries) == 1 and os.path.isdir(os.path.join(td, entries[0])) else td
            shutil.copytree(src, dest)

        # validação mínima: config.ini / oto.ini ou wavs
        has_cfg = any(
            os.path.isfile(os.path.join(dest, n))
            for n in ("config.ini", "oto.ini", "character.txt", "character.yaml", "leapsinger.yaml")
        )
        has_wav = any(
            f.lower().endswith(".wav")
            for root, _, files in os.walk(dest)
            for f in files
        )
        if not (has_cfg or has_wav):
            shutil.rmtree(dest, ignore_errors=True)
            raise RuntimeError(
                tr("O ZIP não parece um voicebank UTAU (faltam config.ini/oto.ini ou ficheiros .wav).")
            )
        self.lib.add(dest)
        return dest

    def _remove(self):
        info = self._current()
        if info:
            self.lib.remove(info["path"]); self.refresh()

    def _ask_password(self, confirm=False):
        pw, ok = QInputDialog.getText(self, tr("Palavra-passe"),
                                      tr("Palavra-passe (deixe vazio para usar a chave embutida,\n"
                                         "que apenas ofusca os ficheiros):"),
                                      QLineEdit.Password)
        if not ok:
            return False, None
        if confirm and pw:
            pw2, ok2 = QInputDialog.getText(self, tr("Palavra-passe"), tr("Repita a palavra-passe:"),
                                            QLineEdit.Password)
            if not ok2 or pw2 != pw:
                QMessageBox.warning(self, tr("Palavra-passe"), tr("As palavras-passe não coincidem."))
                return False, None
        return True, (pw or None)

    def _run(self, text, fn, *args, on_done=None):
        dlg = QProgressDialog(text, None, 0, 0, self)
        dlg.setWindowModality(Qt.WindowModal); dlg.setMinimumDuration(0); dlg.show()
        w = Worker(fn, *args)
        self._workers.append(w)

        def finish(res=None):
            dlg.close(); self._workers.remove(w)
            if on_done:
                on_done(res)

        def fail(msg):
            dlg.close(); self._workers.remove(w)
            QMessageBox.critical(self, tr("Erro"), msg)
        w.done.connect(finish); w.failed.connect(fail); w.start()

    @staticmethod
    def _thumbnail(data: bytes | None, size: int = 256) -> str | None:
        """Miniatura PNG (base64) da imagem do personagem, para o cabeçalho do .chrvoice."""
        img = QImage()
        if not data or not img.loadFromData(data):
            return None
        if max(img.width(), img.height()) > size:
            img = img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        raw = bytes(ba)
        return base64.b64encode(raw).decode("ascii") if 0 < len(raw) <= 300_000 else None

    def _export(self):
        info = self._current()
        if not info or info["encrypted"]:
            QMessageBox.information(self, tr("Encriptar"), tr("Selecione um cantor que seja uma pasta."))
            return
        ok, pw = self._ask_password(confirm=True)
        if not ok:
            return
        default = os.path.join(os.path.dirname(info["path"]), info["name"] + ".chrvoice")
        out, _ = QFileDialog.getSaveFileName(self, tr("Guardar .chrvoice"), default,
                                             "ChrVoice (*.chrvoice)")
        if not out:
            return
        meta = {"name": info["name"], "author": info["author"], "description": info["description"]}
        thumb = self._thumbnail(self.lib.image(info["path"]))
        if thumb:   # a imagem do personagem vai no cabeçalho (em claro) para aparecer sem abrir o cantor
            meta["image"] = thumb

        def job(progress=None):
            crypto.pack_folder(info["path"], out, pw, meta, progress)
            return out
        self._run(tr("A encriptar…"), job, on_done=lambda p: (self.lib.add(p), self.refresh(p)))
