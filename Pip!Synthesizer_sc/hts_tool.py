"""HtsTool (substitui o HtsToolGui.exe): põe uma voz treinada dentro de um .tsvoice original do CeVIO.

Uso com janela:   python hts_tool.py
Uso na consola:   python hts_tool.py CEVIO_ORIGINAL.tsvoice VOZ_TREINADA.htsvoice [-o saida.tsvoice] [--parts mgc,bap,dur]

O HtsToolGui.exe antigo juntava as árvores do modelo genérico às do CeVIO ("híbrido"); o CeVIO recusava ou
cantava com erros nas transições. Esta versão mantém as árvores do CeVIO e só troca os valores das folhas
(ver vendor/tsdevkit/transplant.py).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(HERE, "vendor")
if VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)

from tsdevkit import transplant as T  # noqa: E402


def default_output(voice_path, parts):
    stem = os.path.splitext(voice_path)[0]
    return f"{stem}_cevio_{'_'.join(parts)}.tsvoice"


def run_cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="HtsTool – voz treinada -> .tsvoice do CeVIO")
    ap.add_argument("base", help=".tsvoice original do CeVIO"); ap.add_argument("voice", help="voz treinada (.htsvoice/.tsvoice)")
    ap.add_argument("-o", "--output"); ap.add_argument("--parts", default="mgc,bap", help="mgc,bap,dur,lf0 (dur e lf0 não recomendados)")
    ap.add_argument("--scores", type=int, default=3000)
    ap.add_argument("--consonants", type=float, default=0.7, help="0..1: aproxima o nível das consoantes do do CeVIO (0 = nível da voz treinada)")
    a = ap.parse_args(argv)
    parts = tuple(x for x in a.parts.replace(" ", "").split(",") if x)
    T.transplant(a.base, a.voice, a.output or default_output(a.voice, parts), parts=parts, n_scores=a.scores, consonant_match=a.consonants)


def run_gui():
    from PySide6.QtCore import QThread, Signal, Qt
    from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                                   QFileDialog, QCheckBox, QPlainTextEdit, QGroupBox, QMessageBox, QSpinBox, QDoubleSpinBox)

    class Worker(QThread):
        line = Signal(str); done = Signal(str, bool)

        def __init__(self, base, voice, out, parts, scores, cons):
            super().__init__(); self.a = (base, voice, out, parts, scores, cons)

        def run(self):
            base, voice, out, parts, scores, cons = self.a
            try:
                T.transplant(base, voice, out, parts=parts, n_scores=scores, consonant_match=cons, log=self.line.emit)
                self.done.emit(out, True)
            except Exception as e:  # noqa: BLE001
                self.line.emit(f"ERRO: {e}"); self.done.emit("", False)

    class Win(QWidget):
        def __init__(self):
            super().__init__(); self.setWindowTitle("HtsTool – voz treinada para o CeVIO"); self.resize(720, 560)
            lay = QVBoxLayout(self)
            self.base = self._row(lay, "1. Voz original do CeVIO (.tsvoice) – fornece as árvores", "TSVoice (*.tsvoice *.htsvoice)")
            self.voice = self._row(lay, "2. Voz treinada (.htsvoice, ex.: dudu)", "Voicebank (*.htsvoice *.tsvoice)")
            self.out = self._row(lay, "3. Saída (opcional – por omissão ao lado da voz treinada)", "TSVoice (*.tsvoice)", save=True)
            box = QGroupBox("Partes a transplantar"); h = QHBoxLayout(box)
            self.cb = {}
            for k, txt, on in (("mgc", "Timbre (MGC)", True), ("bap", "Aperiodicidade (BAP)", True), ("dur", "Durações (pode causar deriva de pitch)", False), ("lf0", "Altura (LF0) – não recomendado", False)):
                c = QCheckBox(txt); c.setChecked(on); self.cb[k] = c; h.addWidget(c)
            lay.addWidget(box)
            h2 = QHBoxLayout(); h2.addWidget(QLabel("Nº de partituras aleatórias (mais = melhor, mais lento):"))
            self.sc = QSpinBox(); self.sc.setRange(200, 20000); self.sc.setValue(3000); self.sc.setSingleStep(500); h2.addWidget(self.sc); h2.addStretch(); lay.addLayout(h2)
            h3 = QHBoxLayout(); h3.addWidget(QLabel("Nível das consoantes (0 = como a voz treinada, 1 = como o CeVIO):"))
            self.cons = QDoubleSpinBox(); self.cons.setRange(0.0, 1.0); self.cons.setSingleStep(0.1); self.cons.setValue(0.7); h3.addWidget(self.cons); h3.addStretch(); lay.addLayout(h3)
            self.btn = QPushButton("Gerar voz"); self.btn.clicked.connect(self.go); lay.addWidget(self.btn)
            self.log = QPlainTextEdit(); self.log.setReadOnly(True); lay.addWidget(self.log)

        def _row(self, lay, label, flt, save=False):
            lay.addWidget(QLabel(label)); h = QHBoxLayout(); e = QLineEdit(); b = QPushButton("Procurar…")
            def pick():
                p = (QFileDialog.getSaveFileName(self, label, "", flt)[0] if save else QFileDialog.getOpenFileName(self, label, "", flt)[0])
                if p:
                    e.setText(p)
            b.clicked.connect(pick); h.addWidget(e); h.addWidget(b); lay.addLayout(h); return e

        def go(self):
            base, voice = self.base.text().strip(), self.voice.text().strip()
            parts = tuple(k for k, c in self.cb.items() if c.isChecked())
            if not os.path.isfile(base) or not os.path.isfile(voice):
                QMessageBox.warning(self, "HtsTool", "Escolha a voz original do CeVIO e a voz treinada."); return
            if not parts:
                QMessageBox.warning(self, "HtsTool", "Escolha pelo menos uma parte."); return
            out = self.out.text().strip() or default_output(voice, parts)
            self.btn.setEnabled(False); self.log.clear()
            self.w = Worker(base, voice, out, parts, self.sc.value(), self.cons.value()); self.w.line.connect(self.log.appendPlainText)
            self.w.done.connect(self.finished); self.w.start()

        def finished(self, out, ok):
            self.btn.setEnabled(True)
            if ok:
                QMessageBox.information(self, "HtsTool", f"Concluído:\n{out}")

    app = QApplication(sys.argv); w = Win(); w.show(); sys.exit(app.exec())


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run_cli(sys.argv[1:])
    else:
        run_gui()
