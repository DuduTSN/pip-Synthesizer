"""Janela «Sobre» (Ajuda → Sobre): banner, versão, lista de versões dos módulos e licenças."""
from __future__ import annotations

import importlib
import importlib.metadata as md
import platform
from html import escape

import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout,
                               QWidget)

from core import crypto, ext, project
from core.i18n import tr
from ui import branding, theme

# Licença do próprio pip!Synthesizer: escreva aqui o texto que quiser mostrar em
# «Informação de licença» (fica no topo da janela). Vazio = não mostra nada.
APP_LICENSE_TEXT = ""

# (nome a mostrar, pacote pip, módulo Python, licença do pacote)
PACKAGES = [
    ("PySide6 (Qt)", "PySide6", "PySide6", "LGPL-3.0 (também GPL / comercial)"),
    ("NumPy", "numpy", "numpy", "BSD-3-Clause"),
    ("SciPy", "scipy", "scipy", "BSD-3-Clause"),
    ("SoundFile", "soundfile", "soundfile", "BSD-3-Clause"),
    ("cryptography", "cryptography", "cryptography", "Apache-2.0 / BSD-3-Clause"),
    ("ONNX Runtime", "onnxruntime", "onnxruntime", "MIT"),
    ("PyYAML", "PyYAML", "yaml", "MIT"),
]


def _version(dist: str, module: str) -> str | None:
    try:
        return md.version(dist)
    except Exception:
        pass
    try:  # programa empacotado sem metadados do pip
        v = getattr(importlib.import_module(module), "__version__", None)
        return str(v) if v else None
    except Exception:
        return None


def module_versions() -> list[tuple[str, str]]:
    rows = [("Python", platform.python_version())]
    for name, dist, module, _lic in PACKAGES:
        rows.append((name, _version(dist, module) or tr("não instalado")))
    rows.append((tr("Formato {f}", f=".chrproject"), str(project.VERSION)))
    rows.append((tr("Formato {f}", f=".chrvoice"), str(crypto.VERSION)))
    rows.append((tr("Formato {f}", f=".pipsynth"), str(ext.VERSION)))
    return rows


class LicenseDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Informação de licença"))
        self.resize(500, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        body = QTextBrowser()
        body.setOpenLinks(False)
        parts = []
        if APP_LICENSE_TEXT.strip():
            parts.append(f"<p>{escape(APP_LICENSE_TEXT.strip()).replace(chr(10), '<br>')}</p>")
        parts.append(f"<p>{escape(tr('O pip!Synthesizer usa os componentes de terceiros abaixo, cada um com a sua própria licença. Consulte a licença de cada pacote para os termos completos.'))}</p><ul>")
        for name, _dist, _mod, lic in PACKAGES:
            parts.append(f"<li><b>{escape(name)}</b> — {escape(lic)}</li>")
        parts.append("</ul>")
        parts.append(f"<p>{escape(tr('Se usar um resampler externo, é um programa à parte: aplica-se a licença do respetivo autor.'))}</p>")
        body.setHtml("".join(parts))
        lay.addWidget(body, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton(tr("OK"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        lay.addLayout(row)


CARD_QSS = ("QFrame#acard { background: #000000; border: 3px solid #3c3c3c; border-radius: 3px; }"
            "QFrame#acard QLabel { color: #ffffff; background: transparent; }")


class _Matrix(QWidget):
    """Fundo da janela «Sobre»: dígitos binários a cair sobre o azul do tema + banner cinzento com o logótipo."""
    W, H = 960, 480
    STEP_X, STEP_Y = 22, 19

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.W, self.H)
        rnd = random.Random(5)
        n = self.W // self.STEP_X + 1
        self._cols = [("".join(rnd.choice("01") for _ in range(60)), rnd.uniform(0.5, 1.6), rnd.uniform(0, 60),
                       rnd.choice((0.35, 0.55, 0.8, 1.0))) for _ in range(n)]
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(70)

    def _tick(self):
        self._t += 0.07
        self.update()

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, 0, self.H)
        top, bot = QColor(th.panel2), QColor(th.bg)
        g.setColorAt(0, top)
        g.setColorAt(1, bot)
        p.fillRect(self.rect(), QBrush(g))
        f = QFont("Consolas")
        f.setStyleHint(QFont.Monospace)
        f.setPixelSize(14)
        p.setFont(f)
        base = QColor(th.accent2)
        rows = self.H // self.STEP_Y + 1
        trail = 16
        for i, (digits, speed, phase, strength) in enumerate(self._cols):
            x = i * self.STEP_X + 4
            head = (self._t * speed * 3 + phase) % (rows + trail)
            for k in range(trail):
                row = int(head) - k
                if 0 <= row < rows:
                    c = QColor(base)
                    c.setAlpha(int((200 if k == 0 else 150 * (1 - k / trail)) * strength))
                    p.setPen(c)
                    p.drawText(QPointF(x, row * self.STEP_Y + 14), digits[(row + i) % len(digits)])
            for row in range(0, rows, 4):                  # dígitos fracos e parados, como na referência
                c = QColor(base)
                c.setAlpha(int(34 * strength))
                p.setPen(c)
                p.drawText(QPointF(x, row * self.STEP_Y + 14), digits[(row * 3 + i) % len(digits)])
        # banner cinzento com o logótipo
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#3a3a3a"))
        p.drawRoundedRect(QRectF(30, 128, 690, 192), 3, 3)
        branding.paint_logo(p, QRectF(50, 142, 520, 110), white=True)


def _card(parent, x, y, w, h):
    f = QFrame(parent)
    f.setObjectName("acard")
    f.setStyleSheet(CARD_QSS)
    f.setGeometry(x, y, w, h)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 8, 12, 8)
    lay.setSpacing(2)
    return f, lay


def _cap(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setStyleSheet("color:#9fb4d6; font-size:8pt; letter-spacing:1px;")
    return lb


class AboutDialog(QDialog):
    def __init__(self, app_name: str, version: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Sobre o {app}", app=app_name))
        self.setFixedSize(_Matrix.W, _Matrix.H)
        bg = _Matrix(self)

        tab, tl = _card(bg, 30, 92, 215, 34)       # «etiqueta» sobre o banner (como na referência)
        tl.setContentsMargins(12, 4, 12, 4)
        tl.addWidget(QLabel(f"{app_name} · v{version}"))

        desc = QLabel(tr("Um sintetizador de voz criado com Python, com resampler externo ou motor PSOLA experimental, "
                         "voicebanks em pasta ou encriptados (.chrvoice) e projetos .chrproject."), bg)
        desc.setWordWrap(True)
        desc.setGeometry(50, 258, 650, 54)
        desc.setStyleSheet("color:#dfe7f5; background:transparent; font-size:10pt;")

        _, vl = _card(bg, 300, 26, 190, 80)
        vl.addWidget(_cap(tr("Versão {v}", v="").strip().upper() or "VERSÃO"))
        big = QLabel(version)
        big.setStyleSheet("font-size:24pt; font-weight:700;")
        vl.addWidget(big)

        _, pl = _card(bg, 520, 40, 150, 66)
        pl.addWidget(_cap("PYTHON"))
        pv = QLabel(platform.python_version())
        pv.setStyleSheet("font-size:14pt; font-weight:600;")
        pl.addWidget(pv)

        _, ml = _card(bg, 748, 110, 190, 330)
        ml.addWidget(_cap(tr("Versões dos módulos:")))
        rows = "".join(f"<tr><td style='padding-right:10px; color:#9fb4d6'>{escape(n)}</td><td>{escape(v)}</td></tr>"
                       for n, v in module_versions())
        mods = QLabel(f"<table cellspacing='4' style='font-size:9pt'>{rows}</table>")
        mods.setTextFormat(Qt.RichText)
        mods.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ml.addWidget(mods, 1)

        _, cl = _card(bg, 30, 344, 300, 96)
        cl.addWidget(_cap(tr("Criado por").upper()))
        who = QLabel("Dudu")
        who.setStyleSheet("font-size:15pt; font-weight:700;")
        cl.addWidget(who)
        cl.addWidget(QLabel("UniverStars; BETWEEN WORLDS"))

        _, al = _card(bg, 360, 366, 360, 74)
        row = QHBoxLayout()
        b_lic = QPushButton(tr("Informação de licença"))
        b_lic.clicked.connect(lambda: LicenseDialog(self).exec())
        ok = QPushButton(tr("OK"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(b_lic)
        row.addWidget(ok)
        al.addStretch(1)
        al.addLayout(row)
        al.addStretch(1)
