#!/usr/bin/env python
"""Ferramenta de suplementos do pip!Synthesizer — cria pastas modelo, empacota `.pipsynth`
e verifica licenças. Corre **à parte** do programa (é uma ferramenta do programador).

    python ext_pack_tool.py                       # interface gráfica
    python ext_pack_tool.py novo meupack --type vocal
    python ext_pack_tool.py empacotar meupack -o meupack.pipsynth
    python ext_pack_tool.py empacotar meupack --exigir-codigo --code ABCD-EFGH-JKLM-NPQR
    python ext_pack_tool.py ler meupack.pipsynth --code ABCD-EFGH-JKLM-NPQR
    python ext_pack_tool.py codigo

Formato do suplemento: uma pasta com `extconfig.txt` (o manifesto) + o conteúdo, compactada
em zip e encriptada com AES-256-GCM (como o .chrvoice), com assinatura HMAC no cabeçalho.
Depois é só pôr o `.pipsynth` na pasta `ext/` do programa.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core import ext               # noqa: E402
from core.i18n import tr           # noqa: E402

TYPES = ("vocal", "theme", "sound", "lang")
TYPE_HINTS = {
    "vocal": "Cole aqui a pasta do voicebank (wavs + config.ini / oto.ini) ou um .chrvoice já empacotado.",
    "theme": "Escreva as cores no theme.json (a ferramenta cria um modelo).",
    "sound": "Ponha o resampler.exe (ou os ficheiros do vocoder) nesta pasta.",
    "lang": "Escreva as correspondências «letra = alias» no aliases.txt.",
}
TYPE_LABELS = {
    "vocal": "vocal — voz (voicebank)",
    "theme": "theme — tema",
    "sound": "sound — resampler / vocoder",
    "lang": "lang — phonemizer",
}

CONFIG_TEMPLATE = """# Manifesto do suplemento pip!Synthesizer (extconfig.txt)
# type: vocal (voicebank) | theme (tema) | sound (resampler/vocoder) | lang (phonemizer)
type = {type}
id = {id}
name = {name}
author =
version = 1.0
description =
# require_code = yes          <- descomente para o suplemento exigir código de licença
"""

THEME_EXAMPLE_HINT = """# tema.json: todas as cores em #rrggbb (o modelo já vem pronto a usar)
# id e label são mandados pelo extconfig.txt (id e name)
"""

ALIASES_EXAMPLE = """# aliases.txt do phonemizer: «letra = alias» por linha (uma # comenta)
# Exemplos (apague e ponha os seus):
a = a
ka = ka
olá = ola
"""


# ------------------------------------------------------------------ modelo de pasta
def new_folder(folder: str, type_: str) -> str:
    """Cria a pasta do suplemento com o extconfig.txt e os ficheiros modelo."""
    if type_ not in TYPES:
        raise SystemExit(tr("type inválido: {t} (use {all})", t=type_, all=", ".join(TYPES)))
    os.makedirs(folder, exist_ok=True)
    name = os.path.basename(os.path.normpath(folder))
    cfg_path = os.path.join(folder, "extconfig.txt")
    if not os.path.exists(cfg_path):
        with open(cfg_path, "w", encoding="utf-8") as f:
            f.write(CONFIG_TEMPLATE.format(type=type_, id=name.lower().replace(" ", "_"),
                                           name=name))
    if type_ == "theme":
        tp = os.path.join(folder, "theme.json")
        if not os.path.exists(tp):
            try:
                from dataclasses import asdict
                from ui import theme
                data = asdict(theme.THEMES[0])
                data["splash"] = list(data["splash"])
                data["id"] = ""
                data["label"] = ""
                with open(tp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001  (sem PySide6: fica só o aviso)
                print(tr("AVISO: não consegui criar o theme.json: {e}", e=e))
        with open(os.path.join(folder, "LEIA-ME.txt"), "w", encoding="utf-8") as f:
            f.write(THEME_EXAMPLE_HINT)
    elif type_ == "lang":
        ap = os.path.join(folder, "aliases.txt")
        if not os.path.exists(ap):
            with open(ap, "w", encoding="utf-8") as f:
                f.write(ALIASES_EXAMPLE)
    print(tr("Pasta criada: {f}", f=folder))
    print(tr("1. Edite o extconfig.txt"))
    print("2.", tr(TYPE_HINTS[type_]))
    print(tr("3. python ext_pack_tool.py empacotar {f}", f=folder))
    return folder


def pack(folder: str, out: str | None, codes: list[str], require_code: bool) -> str:
    """Empacota a pasta (cria/atualiza o extconfig.txt se preciso)."""
    cfg_path = os.path.join(folder, "extconfig.txt")
    if not os.path.isfile(cfg_path):
        raise SystemExit(tr("Falta o {p} — corra: python ext_pack_tool.py novo \"{f}\" --type vocal",
                            p=cfg_path, f=folder))
    if require_code or codes:
        with open(cfg_path, "r", encoding="utf-8") as f:
            text = f.read()
        if not ext.parse_extconfig(text).get("require_code"):
            with open(cfg_path, "a", encoding="utf-8") as f:
                f.write("\nrequire_code = yes\n")
            print(tr("require_code = yes acrescentado ao extconfig.txt"))
    if codes and not ext.parse_extconfig(open(cfg_path, encoding="utf-8").read()).get("require_code"):
        raise SystemExit(tr("Os --code só fazem sentido com require_code = yes no extconfig.txt."))
    out = out or (os.path.basename(os.path.normpath(folder)) + ".pipsynth")

    if require_code and not codes:
        print(tr("AVISO: vai criar um suplemento que exige código, mas não gravou nenhum código "
                 "— ninguém o poderá ativar. Use --code (ou «Gerar código» na interface)."))

    def progress(i, n):
        print(tr("\r  a compactar {i}/{n}", i=i, n=n), end="", flush=True)

    ext.pack_folder(folder, out, codes=codes, progress=progress)
    print()
    info = ext.read_header(out)
    print(tr("Criado: {p} ({s} bytes)", p=out, s=os.path.getsize(out)))
    print(tr("  id={id} type={type} versão={v}", id=info["id"], type=info["type"],
             v=info.get("version")))
    print(tr("  assinatura={sig} | exige código={req} | códigos gravados={n}",
             sig=tr("VÁLIDA") if info["signature_ok"] else tr("INVÁLIDA"),
             req=info["code_required"], n=len(info.get("keycheck") or [])))
    print(tr("Passe o ficheiro para a pasta ext/ do programa."))
    return out


def inspect(path: str, code: str | None) -> int:
    """Mostra o cabeçalho de um .pipsynth (e verifica um código, se derem)."""
    info = ext.read_header(path)
    print(tr("Ficheiro: {p} ({s} bytes)", p=path, s=os.path.getsize(path)))
    for k in ("id", "name", "author", "description", "type", "version", "created"):
        if info.get(k):
            print(f"  {k}: {info[k]}")
    print(tr("  assinatura: {sig}",
             sig=tr("INVÁLIDA (alterado ou não oficial)") if not info["signature_ok"]
             else tr("VÁLIDA")))
    print(tr("  exige código de licença: {s}", s=tr("sim") if info["code_required"] else tr("não")))
    if info.get("keycheck"):
        print(tr("  códigos aceites: {n}", n=len(info["keycheck"])))
    if code:
        ok = ext.check_code(info["id"], code, info)
        print(tr("  código {c}: {s}", c=code, s=tr("VÁLIDO") if ok else tr("inválido")))
        return 0 if ok else 1
    return 0 if info["signature_ok"] else 1


# ------------------------------------------------------------------ interface gráfica
def run_gui() -> int:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
                                   QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                                   QListWidget, QMessageBox, QPlainTextEdit, QPushButton,
                                   QVBoxLayout, QWidget)

    app = QApplication(sys.argv)
    app.setApplicationName("pip!Synthesizer – Empacotar suplementos")
    try:
        from ui import theme
        app.setStyle("Fusion")
        theme.apply(app, "noite")
    except Exception:  # noqa: BLE001
        app.setStyle("Fusion")

    def ask(parent, title, label, default=""):
        from PySide6.QtWidgets import QInputDialog
        return QInputDialog.getText(parent, title, label, text=default)

    class Tool(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle(tr("pip!Synthesizer — empacotar suplementos (.pipsynth)"))
            self.resize(860, 640)

            top = QHBoxLayout()
            self.folder = QLineEdit()
            self.folder.setPlaceholderText(tr("pasta do suplemento (contém o extconfig.txt)"))
            b_browse = QPushButton(tr("Procurar…"))
            b_browse.clicked.connect(self._browse)
            b_new = QPushButton(tr("Nova pasta…"))
            b_new.clicked.connect(self._new)
            top.addWidget(QLabel(tr("Pasta:")))
            top.addWidget(self.folder, 1)
            top.addWidget(b_browse)
            top.addWidget(b_new)

            self.type = QComboBox()
            for t in TYPES:
                self.type.addItem(tr(TYPE_LABELS[t]), t)
            self.type.currentIndexChanged.connect(self._kind_changed)
            self.ident = QLineEdit()
            self.name = QLineEdit()
            self.author = QLineEdit()
            self.version = QLineEdit("1.0")
            self.description = QLineEdit()
            self.require_code = QCheckBox(tr("Exigir código de licença (suplemento pago)"))
            f = QFormLayout()
            f.addRow("type:", self.type)
            f.addRow("id:", self.ident)
            f.addRow("name:", self.name)
            f.addRow("author:", self.author)
            f.addRow("version:", self.version)
            f.addRow("description:", self.description)
            f.addRow("", self.require_code)
            g_cfg = QGroupBox("extconfig.txt")
            g_cfg.setLayout(f)

            # -- campos específicos de cada tipo
            self.sound_kind = QComboBox()
            self.sound_kind.addItems(["resampler", "vocoder"])
            self.sound_file = QLineEdit()
            self.sound_file.setPlaceholderText(tr("ex.: resampler.exe"))
            self.vocoder = QLineEdit()
            self.vocoder.setPlaceholderText(tr("ex.: nsf_hifigan"))
            self.lang_base = QComboBox()
            self.lang_base.addItems(["cv", "direct", "vcv", "cvvc"])
            self.aliases = QLineEdit("aliases.txt")
            self.theme_file = QLineEdit("theme.json")
            f2 = QFormLayout()
            f2.addRow("sound:", self.sound_kind)
            f2.addRow("file:", self.sound_file)
            f2.addRow("vocoder:", self.vocoder)
            f2.addRow("base:", self.lang_base)
            f2.addRow("aliases:", self.aliases)
            f2.addRow("file:", self.theme_file)
            g_kind = QGroupBox(tr("Campos do tipo"))
            g_kind.setLayout(f2)
            self.g_kind = g_kind
            self.sound_kind.currentTextChanged.connect(self._kind_changed)
            self._kind_changed()

            # -- códigos de licença
            self.codes = QListWidget()
            b_gen = QPushButton(tr("Gerar código"))
            b_gen.clicked.connect(self._gen_code)
            b_del = QPushButton(tr("Remover código"))
            b_del.clicked.connect(lambda: self.codes.takeItem(self.codes.currentRow())
                                  if self.codes.currentRow() >= 0 else None)
            b_paste = QPushButton(tr("Colar…"))
            b_paste.clicked.connect(self._paste_code)
            row = QHBoxLayout()
            for b in (b_gen, b_del, b_paste):
                row.addWidget(b)
            row.addStretch(1)
            g_codes = QGroupBox(tr("Códigos de licença (só com «exigir código»)"))
            vc = QVBoxLayout(g_codes)
            vc.addWidget(self.codes)
            vc.addLayout(row)
            self.g_codes = g_codes

            self.out = QLineEdit()
            self.out.setPlaceholderText(tr("destino do .pipsynth (por omissão: <pasta>.pipsynth)"))
            b_out = QPushButton(tr("Guardar em…"))
            b_out.clicked.connect(self._out)
            row2 = QHBoxLayout()
            row2.addWidget(QLabel(tr("Destino:")))
            row2.addWidget(self.out, 1)
            row2.addWidget(b_out)

            self.log = QPlainTextEdit()
            self.log.setReadOnly(True)
            self.log.setMaximumHeight(140)

            b_load = QPushButton(tr("Ler extconfig.txt"))
            b_load.clicked.connect(lambda: self.load(self.folder.text()))
            b_save = QPushButton(tr("Guardar extconfig.txt"))
            b_save.clicked.connect(self.save)
            b_pack = QPushButton(tr("Empacotar → .pipsynth"))
            b_pack.setObjectName("primary")
            b_pack.clicked.connect(self._pack)
            b_test = QPushButton(tr("Testar .pipsynth…"))
            b_test.clicked.connect(self._test)
            b_open = QPushButton(tr("Abrir pasta"))
            b_open.clicked.connect(lambda: os.startfile(self.folder.text())
                                   if os.path.isdir(self.folder.text()) else None)
            row3 = QHBoxLayout()
            for b in (b_load, b_save, b_test, b_open):
                row3.addWidget(b)
            row3.addStretch(1)
            row3.addWidget(b_pack)

            lay = QVBoxLayout(self)
            lay.addLayout(top)
            lay.addWidget(g_cfg)
            lay.addWidget(self.g_kind)
            lay.addWidget(self.g_codes)
            lay.addLayout(row2)
            lay.addLayout(row3)
            lay.addWidget(QLabel(tr("Registo:")))
            lay.addWidget(self.log, 1)
            self.folder.editingFinished.connect(lambda: self.load(self.folder.text()))

        # ------------------------------------------------------------ ações
        def say(self, text: str):
            self.log.appendPlainText(text)

        def _browse(self):
            d = QFileDialog.getExistingDirectory(self, tr("Pasta do suplemento"),
                                                 self.folder.text())
            if d:
                self.folder.setText(d)
                self.load(d)

        def _new(self):
            d = QFileDialog.getExistingDirectory(self, tr("Onde criar a pasta do suplemento"))
            if not d:
                return
            name, ok = ask(self, tr("Nova pasta"), tr("Nome da pasta:"), "meu_suplemento")
            if not ok or not name:
                return
            folder = os.path.join(d, name)
            new_folder(folder, self.type.currentData())
            self.folder.setText(folder)
            self.load(folder)

        def load(self, folder: str):
            path = os.path.join(folder, "extconfig.txt")
            if not os.path.isfile(path):
                self.say(tr("Não encontrei {p}", p=path))
                return
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                cfg = ext.parse_extconfig(f.read())
            self.type.setCurrentIndex(max(0, self.type.findData(cfg.get("type", "vocal"))))
            self.ident.setText(cfg.get("id", ""))
            self.name.setText(cfg.get("name", ""))
            self.author.setText(cfg.get("author", ""))
            self.version.setText(cfg.get("version", "1.0"))
            self.description.setText(cfg.get("description", ""))
            self.require_code.setChecked(cfg.get("require_code", "").lower()
                                         in ("1", "yes", "true", "sim"))
            self.sound_kind.setCurrentText(cfg.get("sound", "resampler"))
            self.sound_file.setText(cfg.get("file", "") if cfg.get("type") == "sound" else "")
            self.vocoder.setText(cfg.get("vocoder", ""))
            self.lang_base.setCurrentText(cfg.get("base", "cv"))
            self.aliases.setText(cfg.get("aliases", "aliases.txt"))
            self.theme_file.setText(cfg.get("file", "theme.json"))
            self._kind_changed()
            self.out.setText(os.path.join(folder,
                                          os.path.basename(os.path.normpath(folder)) + ".pipsynth"))
            self.say(tr("Lido {p}", p=path))

        def save(self) -> bool:
            folder = self.folder.text().strip()
            if not folder:
                QMessageBox.warning(self, tr("Suplementos"), tr("Escolha primeiro a pasta."))
                return False
            lines = ["# Manifesto do suplemento pip!Synthesizer (extconfig.txt)",
                     f"type = {self.type.currentData()}",
                     f"id = {self.ident.text().strip() or os.path.basename(os.path.normpath(folder))}",
                     f"name = {self.name.text().strip()}",
                     f"author = {self.author.text().strip()}",
                     f"version = {self.version.text().strip() or '1.0'}",
                     f"description = {self.description.text().strip()}"]
            if self.require_code.isChecked():
                lines.append("require_code = yes")
            t = self.type.currentData()
            if t == "sound":
                lines.append(f"sound = {self.sound_kind.currentText()}")
                if self.sound_kind.currentText() == "resampler":
                    lines.append(f"file = {self.sound_file.text().strip()}")
                else:
                    lines.append(f"vocoder = {self.vocoder.text().strip()}")
            elif t == "lang":
                lines.append(f"base = {self.lang_base.currentText()}")
                lines.append(f"aliases = {self.aliases.text().strip() or 'aliases.txt'}")
            elif t == "theme":
                lines.append(f"file = {self.theme_file.text().strip() or 'theme.json'}")
            try:
                os.makedirs(folder, exist_ok=True)
                with open(os.path.join(folder, "extconfig.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
            except OSError as e:
                QMessageBox.critical(self, tr("Suplementos"), str(e))
                return False
            self.say(tr("Guardado extconfig.txt"))
            return True

        def _kind_changed(self, *_):
            t = self.type.currentData()
            k = self.sound_kind.currentText()
            self.g_kind.setVisible(t in ("sound", "lang", "theme"))
            self.sound_kind.setVisible(t == "sound")
            self.sound_file.setVisible(t == "sound" and k == "resampler")
            self.vocoder.setVisible(t == "sound" and k == "vocoder")
            self.lang_base.setVisible(t == "lang")
            self.aliases.setVisible(t == "lang")
            self.theme_file.setVisible(t == "theme")

        def _gen_code(self):
            self.codes.addItem(ext.make_code())
            self.require_code.setChecked(True)

        def _paste_code(self):
            text, ok = ask(self, tr("Código de licença"), tr("Código:"))
            if ok and text.strip():
                self.codes.addItem(text.strip())
                self.require_code.setChecked(True)

        def _out(self):
            path, _ = QFileDialog.getSaveFileName(self, tr("Guardar suplemento"),
                                                  self.out.text() or "suplemento.pipsynth",
                                                  tr("Suplemento pip!Synthesizer (*.pipsynth)"))
            if path:
                self.out.setText(path)

        def _pack(self):
            if not self.save():
                return
            folder = self.folder.text().strip()
            out = self.out.text().strip() or os.path.join(
                folder, os.path.basename(os.path.normpath(folder)) + ".pipsynth")
            codes = [self.codes.item(i).text() for i in range(self.codes.count())]
            if self.require_code.isChecked() and not codes:
                if QMessageBox.question(
                        self, tr("Suplementos"),
                        tr("Este suplemento vai exigir código de licença, mas não há nenhum "
                           "código gravado — ninguém o poderá ativar.\n\nCriar mesmo assim?")
                ) != QMessageBox.Yes:
                    return
                self.say(tr("AVISO: suplemento com require_code sem códigos gravados."))
            try:
                path = ext.pack_folder(folder, out, codes=codes)
            except (ext.ExtError, OSError, ValueError) as e:
                QMessageBox.critical(self, tr("Suplementos"), str(e))
                self.say(tr("ERRO: {e}", e=e))
                return
            info = ext.read_header(path)
            self.say(tr("OK: {p} ({s} bytes) — assinatura {sig}, exige código={req}",
                        p=path, s=os.path.getsize(path),
                        sig=tr("VÁLIDA") if info["signature_ok"] else tr("INVÁLIDA"),
                        req=info["code_required"]))
            QMessageBox.information(self, tr("Suplementos"),
                                    tr("Suplemento criado:\n{p}\n\n"
                                       "Passe-o para a pasta ext/ do programa.", p=path))

        def _test(self):
            path, _ = QFileDialog.getOpenFileName(self, tr("Testar suplemento"), "",
                                                  tr("Suplemento pip!Synthesizer (*.pipsynth)"))
            if not path:
                return
            try:
                info = ext.read_header(path)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(self, tr("Suplementos"), str(e))
                return
            lines = [tr("nome: {v}", v=info.get("name")), tr("tipo: {v}", v=info.get("type")),
                     tr("versão: {v}", v=info.get("version")),
                     tr("assinatura: {v}", v=tr("VÁLIDA") if info["signature_ok"]
                        else tr("INVÁLIDA")),
                     tr("exige código: {v}", v=tr("sim") if info["code_required"] else tr("não"))]
            if info.get("keycheck"):
                lines.append(tr("códigos aceites: {n}", n=len(info["keycheck"])))
                code, ok = ask(self, tr("Testar código"), tr("Código de licença:"))
                if ok and code.strip():
                    lines.append(tr("código: {v}",
                                    v=tr("VÁLIDO") if ext.check_code(info["id"], code, info)
                                    else tr("inválido")))
            box = QMessageBox(self)
            box.setWindowTitle(tr("Suplementos"))
            box.setText("\n".join(lines))
            box.exec()

    win = Tool()
    win.show()
    return app.exec()


# ------------------------------------------------------------------ linha de comandos
def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=tr("Cria e empacota suplementos .pipsynth "
                                              "do pip!Synthesizer."))
    sub = p.add_subparsers(dest="cmd")

    n = sub.add_parser("novo", help=tr("cria a pasta do suplemento com o extconfig.txt modelo"))
    n.add_argument("pasta")
    n.add_argument("--type", required=True, choices=TYPES, dest="type")

    e = sub.add_parser("empacotar", help=tr("pasta → .pipsynth"))
    e.add_argument("pasta")
    e.add_argument("-o", "--out")
    e.add_argument("--code", action="append", default=[],
                   help=tr("código de licença (repetível)"))
    e.add_argument("--exigir-codigo", action="store_true",
                   help=tr("escreve require_code = yes no extconfig.txt"))

    l = sub.add_parser("ler", help=tr("mostra o cabeçalho de um .pipsynth"))
    l.add_argument("ficheiro")
    l.add_argument("--code", help=tr("verifica um código de licença"))

    sub.add_parser("codigo", help=tr("gera um código de licença aleatório"))

    if len(argv) > 1:
        a = p.parse_args(argv[1:])
        if a.cmd == "novo":
            new_folder(a.pasta, a.type)
            return 0
        if a.cmd == "empacotar":
            pack(a.pasta, a.out, a.code, a.exigir_codigo)
            return 0
        if a.cmd == "ler":
            return inspect(a.ficheiro, a.code)
        if a.cmd == "codigo":
            print(ext.make_code())
            return 0
        p.print_help()
        return 0
    return run_gui()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
