"""Interface gráfica (PySide6) do TSDevKit: cada separador executa um comando da CLI e mostra o log."""
import os
import sys
from PySide6.QtCore import QProcess, QProcessEnvironment
from PySide6.QtWidgets import (QApplication, QMainWindow, QTabWidget, QWidget, QFormLayout, QLineEdit, QPushButton,
                               QHBoxLayout, QVBoxLayout, QFileDialog, QPlainTextEdit, QDoubleSpinBox, QCheckBox, QLabel,
                               QSplitter)
from PySide6.QtCore import Qt

PKG_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# kind: open | save | dir | text | float | bool
TABS = [
    ("Converter", "convert", "Converte .tsvoice <-> .htsvoice (pelo tipo do ficheiro de entrada).",
     [("input", "Ficheiro", "open", "Voicebank (*.tsvoice *.htsvoice)"), ("-o", "Saída (opcional)", "save", "")]),
    ("Info", "info", "Resumo do modelo.", [("voice", "Voicebank", "open", "Voicebank (*.tsvoice *.htsvoice)")]),
    ("Exportar", "dump", "Exporta PDFs, perguntas e árvores para uma pasta.",
     [("voice", "Voicebank", "open", "Voicebank (*.tsvoice *.htsvoice)"), ("outdir", "Pasta de saída", "dir", "")]),
    ("Labels", "labels", "Partitura (.json/.ust) -> labels full-context.",
     [("score", "Partitura", "open", "Partitura (*.json *.ust)"), ("-o", "Saída .lab", "save", "")]),
    ("Cobertura", "check", "Quantas perguntas do modelo o gerador de labels consegue ativar.",
     [("voice", "Voicebank", "open", "Voicebank (*.tsvoice *.htsvoice)"), ("--songs", "Nº de músicas", "text", "40"), ("--list", "Listar as que falham", "bool", "")]),
    ("Sintetizar", "synth", "Voicebank + partitura -> wav (pré-escuta).",
     [("voice", "Voicebank", "open", "Voicebank (*.tsvoice *.htsvoice)"), ("score", "Partitura", "open", "Partitura (*.json *.ust)"),
      ("-o", "Saída .wav", "save", "WAV (*.wav)"), ("--transpose", "Transposição (semitons)", "text", "0")]),
    ("Transplantar (CeVIO)", "transplant", "Põe uma voz treinada dentro de um .tsvoice original do CeVIO (usa as árvores do CeVIO).",
     [("base", "1. .tsvoice original do CeVIO", "open", "Voicebank (*.tsvoice *.htsvoice)"), ("voice", "2. Voz treinada", "open", "Voicebank (*.htsvoice *.tsvoice)"),
      ("-o", "Saída (.tsvoice)", "save", "TSVoice (*.tsvoice)"), ("--parts", "Partes (mgc,bap,dur,lf0)", "text", "mgc,bap"),
      ("--scores", "Nº de partituras (mais = melhor)", "text", "3000")]),
    ("Treinar do zero", "train", "Pasta com pares nome.wav + nome.json/.ust.",
     [("data", "Pasta de dados", "dir", ""), ("-o", "Voicebank de saída", "save", "Voicebank (*.htsvoice *.tsvoice)"),
      ("--name", "Nome", "text", "TSDEVKIT voice"), ("--mdl", "MDL (maior = árvores menores)", "text", "1.0"),
      ("--fallback-analysis", "Usar analisador de reserva (sem pyworld)", "bool", "")]),
    ("Fine-tuning", "finetune", "Adaptação MAP de um voicebank existente.",
     [("voice", "Voicebank base", "open", "Voicebank (*.tsvoice *.htsvoice)"), ("data", "Pasta de dados", "dir", ""),
      ("-o", "Voicebank de saída", "save", "Voicebank (*.htsvoice *.tsvoice)"), ("--tau", "Tau (maior = adapta menos)", "text", "20"),
      ("--fallback-analysis", "Usar analisador de reserva (sem pyworld)", "bool", "")]),
]


class CmdTab(QWidget):
    def __init__(self, cmd, desc, fields, run):
        super().__init__()
        self.cmd, self.fields, self.widgets = cmd, fields, {}
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(desc))
        form = QFormLayout()
        lay.addLayout(form)
        for key, label, kind, extra in fields:
            if kind == "bool":
                w = QCheckBox()
                form.addRow(label, w)
            else:
                e = QLineEdit(extra if kind == "text" else "")
                row = QHBoxLayout(); row.addWidget(e)
                if kind in ("open", "save", "dir"):
                    b = QPushButton("…"); b.clicked.connect(lambda _=False, e=e, k=kind, x=extra: self.browse(e, k, x)); row.addWidget(b)
                holder = QWidget(); holder.setLayout(row); row.setContentsMargins(0, 0, 0, 0)
                form.addRow(label, holder)
                w = e
            self.widgets[key] = (w, kind)
        btn = QPushButton("Executar"); btn.clicked.connect(lambda: run(self.build_args()))
        lay.addWidget(btn); lay.addStretch(1)

    def browse(self, edit, kind, flt):
        if kind == "open":
            p, _ = QFileDialog.getOpenFileName(self, "Escolher", "", flt)
        elif kind == "save":
            p, _ = QFileDialog.getSaveFileName(self, "Guardar como", "", flt)
        else:
            p = QFileDialog.getExistingDirectory(self, "Escolher pasta")
        if p:
            edit.setText(p)

    def build_args(self):
        args = [self.cmd]
        pos, opt = [], []
        for key, label, kind, _ in self.fields:
            w, _k = self.widgets[key]
            if kind == "bool":
                if w.isChecked():
                    opt.append(key)
                continue
            v = w.text().strip()
            if not v:
                continue
            (opt.extend([key, v]) if key.startswith("-") else pos.append(v))
        return args + pos + opt


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TSDevKit")
        self.resize(900, 700)
        self.proc = None
        tabs = QTabWidget()
        for name, cmd, desc, fields in TABS:
            tabs.addTab(CmdTab(cmd, desc, fields, self.run), name)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True)
        split = QSplitter(Qt.Vertical); split.addWidget(tabs); split.addWidget(self.log); split.setSizes([360, 340])
        self.setCentralWidget(split)

    def run(self, args):
        if self.proc is not None and self.proc.state() != QProcess.NotRunning:
            self.log.appendPlainText("(já há um comando a correr)")
            return
        self.log.appendPlainText("\n> tsdevkit " + " ".join(args))
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", PKG_PARENT); env.insert("PYTHONUNBUFFERED", "1"); env.insert("PYTHONIOENCODING", "utf-8")
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(lambda: self.log.appendPlainText(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace").rstrip()))
        self.proc.finished.connect(lambda code, _s: self.log.appendPlainText(f"[terminou com código {code}]"))
        self.proc.start(sys.executable, ["-m", "tsdevkit"] + args)


def main():
    app = QApplication(sys.argv)
    w = Main(); w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
