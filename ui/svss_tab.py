"""Aba SVSS: ferramentas do TSDevKit para voicebanks HTS (.tsvoice / .htsvoice).

Info, converter .tsvoice ⇄ .htsvoice, exportar, labels, cobertura, síntese de pré-escuta,
treino do zero e fine-tuning (MAP). Cada separador corre um comando do TSDevKit
(vendor/tsdevkit) numa thread e mostra o log em tempo real.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog,
    QLineEdit, QPlainTextEdit, QDoubleSpinBox, QSpinBox, QCheckBox, QFormLayout,
    QMessageBox, QProgressBar, QTabWidget,
)

from core import svss_runner
from ui.worker import Worker


@dataclass
class Field:
    key: str            # argumento do CLI: "voice", "-o", "--tau"…  (sem "-" = posicional)
    label: str
    kind: str           # model | open | save | dir | text | int | float | bool
    extra: object = ""  # filtro do diálogo / texto por omissão / (min, max, valor)
    req: bool = False   # obrigatório?
    hint: str = ""      # texto de exemplo (placeholder)


VOICE_FILTER = "Voicebank (*.tsvoice *.htsvoice);;Todos (*.*)"
SCORE_FILTER = "Partitura (*.json *.ust);;Todos (*.*)"

# (separador, comando do CLI, descrição, campos)
TABS = [
    ("Info", "info",
     "Resumo do modelo base: streams, folhas, perguntas e extensões do cabeçalho.",
     [Field("voice", "Modelo", "model", req=True)]),
    ("Converter", "convert",
     "Converte .tsvoice ⇄ .htsvoice (escolhe o sentido pela extensão do ficheiro de entrada).",
     [Field("input", "Ficheiro", "open", VOICE_FILTER, req=True),
      Field("-o", "Saída (opcional)", "save", VOICE_FILTER,
            hint="por omissão, ao lado do original com a outra extensão")]),
    ("Exportar", "dump",
     "Exporta PDFs (.npy), perguntas e árvores do modelo base para uma pasta.",
     [Field("voice", "Modelo", "model", req=True),
      Field("outdir", "Pasta de saída", "dir", req=True)]),
    ("Labels", "labels",
     "Partitura (.json / .ust) → labels full-context.",
     [Field("score", "Partitura", "open", SCORE_FILTER, req=True),
      Field("-o", "Saída .lab", "save", "Label (*.lab)", req=True)]),
    ("Cobertura", "check",
     "Quantas perguntas do modelo o gerador de labels consegue ativar.",
     [Field("voice", "Modelo", "model", req=True),
      Field("--songs", "Nº de músicas", "int", (1, 2000, 40)),
      Field("--list", "Listar as que falham", "bool")]),
    ("Sintetizar", "synth",
     "Modelo base + partitura → .wav de pré-escuta (vocoder do TSDevKit, não é o do CeVIO).",
     [Field("voice", "Modelo", "model", req=True),
      Field("score", "Partitura", "open", SCORE_FILTER, req=True),
      Field("-o", "Saída .wav", "save", "WAV (*.wav)", req=True),
      Field("--transpose", "Transposição (semitons)", "float", (-24.0, 24.0, 0.0)),
      Field("--vib", "Usar stream VIB (experimental)", "bool")]),
    ("Features", "features",
     "Extrai e mostra as features de cada .wav da pasta (precisa do par nome.wav + nome.json/.ust).",
     [Field("data", "Pasta de dados", "dir", req=True),
      Field("--fallback-analysis", "Analisador de reserva (sem pyworld)", "bool")]),
    ("Treinar do zero", "train",
     "Pasta com pares nome.wav + nome.json/.ust (partitura cantada nesse áudio). "
     "Com poucos dados a voz sai pobre: o ideal é ≥ 30–60 min de canto bem anotado.",
     [Field("data", "Pasta de dados", "dir", req=True),
      Field("-o", "Voicebank de saída", "save", "Voicebank (*.htsvoice *.tsvoice)", req=True),
      Field("--name", "Nome", "text", "TSDEVKIT voice"),
      Field("--mdl", "MDL (maior = árvores menores)", "float", (0.01, 100.0, 1.0)),
      Field("--fallback-analysis", "Analisador de reserva (sem pyworld)", "bool")]),
    ("Fine-tuning", "finetune",
     "Adaptação MAP do modelo base com os teus dados (pares nome.wav + nome.json/.ust). "
     "Tau maior = adapta menos; começa com tau altos.",
     [Field("voice", "Modelo base", "model", req=True),
      Field("data", "Pasta de dados", "dir", req=True),
      Field("-o", "Voicebank de saída", "save", "Voicebank (*.htsvoice *.tsvoice)", req=True),
      Field("--tau", "Tau", "float", (0.01, 100000.0, 20.0)),
      Field("--gain-offset", "Ganho (c0) manual", "text", "", hint="vazio = automático"),
      Field("--fallback-analysis", "Analisador de reserva (sem pyworld)", "bool")]),
]


class _LogSignal(QObject):
    line = Signal(str)


class _CmdPanel(QWidget):
    """Um separador: formulário gerado a partir dos Field + botão Executar."""

    def __init__(self, cmd: str, desc: str, fields: list[Field], pick_dir, pick_open, pick_save, run):
        super().__init__()
        self.cmd, self.fields = cmd, fields
        self.widgets: dict[str, QWidget] = {}
        self._run = run
        lay = QVBoxLayout(self)
        d = QLabel(desc)
        d.setWordWrap(True)
        lay.addWidget(d)
        form = QFormLayout()
        lay.addLayout(form)
        for f in fields:
            if f.kind == "model":
                continue          # vem do campo «Modelo base» no topo
            if f.kind == "bool":
                w = QCheckBox()
                form.addRow(f.label, w)
            elif f.kind == "int":
                lo, hi, val = f.extra
                w = QSpinBox(); w.setRange(lo, hi); w.setValue(val)
                form.addRow(f.label, w)
            elif f.kind == "float":
                lo, hi, val = f.extra
                w = QDoubleSpinBox(); w.setRange(lo, hi); w.setValue(val); w.setDecimals(3)
                form.addRow(f.label, w)
            else:
                w = QLineEdit(f.extra if f.kind == "text" else "")
                if f.hint:
                    w.setPlaceholderText(f.hint)
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.addWidget(w, 1)
                if f.kind in ("open", "save", "dir"):
                    b = QPushButton("…")
                    pick = {"open": pick_open, "save": pick_save, "dir": pick_dir}[f.kind]
                    b.clicked.connect(lambda _=False, e=w, p=pick, x=f.extra: p(e, x))
                    row.addWidget(b)
                holder = QWidget()
                holder.setLayout(row)
                form.addRow(f.label, holder)
            self.widgets[f.key] = w
        if any(f.kind == "model" for f in fields):
            note = QLabel("Usa o «Modelo base» indicado no topo.")
            note.setStyleSheet("color:#8a90b0;")
            lay.addWidget(note)
        self.btn = QPushButton("Executar")
        self.btn.setObjectName("primary")
        self.btn.clicked.connect(lambda: run(self))
        lay.addWidget(self.btn)
        lay.addStretch(1)

    def build_args(self, model: str) -> list[str]:
        """Constrói o argv do CLI; levanta ValueError com a mensagem se faltar algo."""
        pos, opt = [], []
        for f in self.fields:
            if f.kind == "model":
                v = model.strip()
                if not v and f.req:
                    raise ValueError("Escolhe o «Modelo base» no topo.")
                pos.append(v)
                continue
            w = self.widgets[f.key]
            if f.kind == "bool":
                if w.isChecked():
                    opt.append(f.key)
                continue
            if f.kind in ("int", "float"):
                v = str(w.value())
            else:
                v = w.text().strip()
            if not v:
                if f.req:
                    raise ValueError(f"Preenche «{f.label}».")
                continue
            if f.key.startswith("-"):
                opt.extend([f.key, v])
            else:
                pos.append(v)
        return [self.cmd] + pos + opt


class SVSSTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self._workers: list[Worker] = []
        self._sig = _LogSignal()

        self.model_path = QLineEdit()
        self.model_path.setPlaceholderText("caminho para .htsvoice ou .tsvoice")
        b_model = QPushButton("Abrir…")
        b_model.clicked.connect(lambda: self._pick_open(self.model_path, VOICE_FILTER))
        top = QHBoxLayout()
        top.addWidget(QLabel("Modelo base:"))
        top.addWidget(self.model_path, 1)
        top.addWidget(b_model)

        self.tabs = QTabWidget()
        self.panels: list[_CmdPanel] = []
        for name, cmd, desc, fields in TABS:
            p = _CmdPanel(cmd, desc, fields, self._pick_dir, self._pick_open, self._pick_save, self._start)
            self.panels.append(p)
            self.tabs.addTab(p, name)

        self.busy = QProgressBar()
        self.busy.setRange(0, 0)          # indeterminada
        self.busy.setTextVisible(False)
        self.busy.setFixedHeight(8)
        self.busy.hide()

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(180)
        self._sig.line.connect(self.log.appendPlainText)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.tabs)
        lay.addWidget(self.busy)
        lay.addWidget(QLabel("Log"))
        lay.addWidget(self.log, 1)

        bundled = svss_runner.bundled_voice()
        if bundled:
            self.model_path.setText(bundled)

    # ── diálogos ────────────────────────────────────────────────────────
    def _pick_dir(self, edit: QLineEdit, _extra=""):
        d = QFileDialog.getExistingDirectory(self, "Pasta", edit.text())
        if d:
            edit.setText(d)

    def _pick_open(self, edit: QLineEdit, filt=""):
        f, _ = QFileDialog.getOpenFileName(self, "Abrir", edit.text(), filt or "Todos (*.*)")
        if f:
            edit.setText(f)

    def _pick_save(self, edit: QLineEdit, filt=""):
        f, _ = QFileDialog.getSaveFileName(self, "Guardar", edit.text(), filt or "Todos (*.*)")
        if f:
            edit.setText(f)

    # ── execução ────────────────────────────────────────────────────────
    def _echo(self, msg: str):
        self.log.appendPlainText(msg)

    def _set_busy(self, on: bool):
        self.busy.setVisible(on)
        self.tabs.setEnabled(not on)
        self.model_path.setEnabled(not on)

    def _start(self, panel: _CmdPanel):
        if self._workers:
            return
        try:
            argv = panel.build_args(self.model_path.text())
        except ValueError as e:
            QMessageBox.warning(self, "SVSS", str(e))
            return
        self._echo("\n> tsdevkit " + " ".join(argv))
        emit = self._sig.line.emit

        def job(progress=None):
            svss_runner.run_cli(argv, emit)
            return None

        w = Worker(job)
        self._workers.append(w)
        self._set_busy(True)

        def ok(_res=None):
            self._echo("[ok]")

        def fail(msg):
            self._echo(f"[ERRO] {msg}")
            QMessageBox.critical(self, "Erro", str(msg)[:800])

        def cleanup():
            if w in self._workers:
                self._workers.remove(w)
            self._set_busy(False)

        w.done.connect(ok)
        w.failed.connect(fail)
        w.finished.connect(cleanup)     # só liberta quando a thread terminou mesmo
        w.start()
