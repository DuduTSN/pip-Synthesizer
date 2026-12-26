"""Menu principal: ecrã inicial (Initialize WorkSpace / Singers / Tools), projetos, cantores
e a página Tools — onde ficam o devkit SVS, as definições e os suplementos."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QSlider, QStackedWidget, QTabWidget, QVBoxLayout,
                               QWidget)

from core.i18n import LANGUAGES, tr
from ui import branding, theme
from ui.about import LicenseDialog
from ui.cache_panel import CachePanel
from ui.ext_tab import ExtTab
from ui.singers_tab import SingersTab
from ui.svss_tab import SVSSTab
from ui.splash import VERSION
from ui.widgets import TextureButton

# Largura da coluna central do menu e dos botões grandes (como no mock)
COL_W = 560
BIG_H = 96
MINI_H = 46


class LogoWidget(QWidget):
    """Logótipo da aplicação no topo do menu inicial."""

    def __init__(self, w: int = COL_W, h: int = 140, parent=None):
        super().__init__(parent)
        self.setFixedSize(w, h)
        theme.bus.changed.connect(self.update)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        branding.paint_logo(p, QRectF(0, 0, self.width(), self.height()))


class ThemeCard(QPushButton):
    picked = Signal(str)

    def __init__(self, t: theme.Theme, parent=None):
        super().__init__(parent)
        self.t = t
        self.setCheckable(True)
        self.setFixedSize(176, 112)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: self.picked.emit(self.t.id))

    def paintEvent(self, _):
        t = self.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(t.bg))
        p.setClipPath(path)
        p.fillRect(QRectF(r.left(), r.top(), r.width(), 22), QColor(t.panel2))
        p.setBrush(QColor(t.accent))
        p.setPen(Qt.NoPen)
        for i in range(3):
            p.drawEllipse(QRectF(r.left() + 10 + i * 14, r.top() + 7, 8, 8))
        for i in range(6):  # linhas coloridas do piano roll
            y = r.top() + 30 + i * 7
            p.fillRect(QRectF(r.left() + 40, y, r.width() - 50, 7), t.row_color(i * 2, False))
        p.fillRect(QRectF(r.left() + 8, r.top() + 30, 26, 42), QColor(t.key_white))
        p.setBrush(QColor(t.accent2))
        p.drawRoundedRect(QRectF(r.left() + 62, r.top() + 44, 40, 7), 3, 3)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(QRectF(r.left() + 96, r.top() + 58, 30, 7), 3, 3)
        p.setClipping(False)
        p.fillRect(QRectF(r.left(), r.bottom() - 28, r.width(), 28), QColor(t.panel))
        p.setPen(QColor(t.text))
        p.drawText(QRectF(r.left() + 10, r.bottom() - 28, r.width() - 20, 28),
                   Qt.AlignVCenter | Qt.AlignLeft, tr(t.label))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(t.accent if self.isChecked() else theme.current().border),
                      3 if self.isChecked() else 1))
        p.drawRoundedRect(r, 14, 14)


class HomePage(QWidget):
    newProject = Signal()
    openProject = Signal()
    openRecent = Signal(str)
    resume = Signal()
    singerChosen = Signal(str)
    portraitChanged = Signal()
    portraitOptsChanged = Signal()
    languageChanged = Signal(str)
    whatsNew = Signal()
    extChanged = Signal()   # suplemento ativado/desativado (para a janela principal)

    def __init__(self, settings, library, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.settings, self.lib = settings, library

        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_menu())        # 0 — ecrã inicial
        self.stack.addWidget(self._page_projects())    # 1
        self.singers = SingersTab(library, use_label=tr("Definir como cantor padrão"))
        self.singers.singerChosen.connect(self._singer)
        self.singers.portraitChanged.connect(self.portraitChanged.emit)
        self.stack.addWidget(self.singers)             # 2
        self.stack.addWidget(self._page_tools())       # 3 — devkit SVS + definições + suplementos

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        body = QVBoxLayout()
        body.setSpacing(0)
        topbar = QHBoxLayout()
        topbar.setContentsMargins(18, 12, 22, 4)
        self.btn_back = QPushButton("← " + tr("Menu principal"))
        self.btn_back.setObjectName("linkBtn")
        self.btn_back.clicked.connect(lambda: self.show_page(0))
        topbar.addWidget(self.btn_back)
        topbar.addStretch(1)
        body.addLayout(topbar)
        body.addWidget(self.stack, 1)
        lay.addLayout(body, 1)
        theme.bus.changed.connect(self.refresh_theme_cards)
        self.show_page(0)
        self.refresh_recent()

    # -------------------------------------------------------------- páginas
    def _page_menu(self) -> QWidget:
        """Ecrã inicial: logótipo + três botões grandes + licença / novidades em baixo."""
        w = QWidget()
        w.setObjectName("page")
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        mid = QHBoxLayout()
        mid.addStretch(1)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addStretch(1)
        col.addWidget(LogoWidget(), 0, Qt.AlignHCenter)
        col.addSpacing(30)

        big = ((tr("Inicializar espaço de trabalho"), self.newProject.emit),
               (tr("Cantores"), lambda: self.show_page(2)),
               (tr("Ferramentas"), lambda: self.show_page(3)))
        for text, fn in big:
            b = TextureButton(text, height=BIG_H, font_size=22, width=COL_W)
            b.clicked.connect(fn)
            col.addWidget(b, 0, Qt.AlignHCenter)
            col.addSpacing(16)

        links = QHBoxLayout()
        links.setSpacing(6)
        links.addStretch(1)
        b_projects = QPushButton(tr("Projetos recentes"))
        b_projects.setObjectName("linkBtn")
        b_projects.clicked.connect(lambda: self.show_page(1))
        self.btn_resume = QPushButton(tr("Continuar a editar"))
        self.btn_resume.setObjectName("linkBtn")
        self.btn_resume.clicked.connect(self.resume.emit)
        self.btn_resume.hide()
        links.addWidget(b_projects)
        links.addWidget(self.btn_resume)
        links.addStretch(1)
        col.addSpacing(4)
        col.addLayout(links)
        col.addStretch(1)
        mid.addLayout(col)
        mid.addStretch(1)
        outer.addLayout(mid, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(40, 0, 40, 24)
        bottom.setSpacing(14)
        b_lic = TextureButton(tr("Licença"), height=MINI_H, font_size=14, width=170)
        b_lic.clicked.connect(lambda: LicenseDialog(self).exec())
        b_wn = TextureButton(tr("O que há de novo?"), height=MINI_H, font_size=14, width=210)
        b_wn.clicked.connect(self.whatsNew.emit)
        bottom.addWidget(b_lic)
        bottom.addWidget(b_wn)
        bottom.addStretch(1)
        ver = QLabel(f"pip!Synthesizer v{VERSION}")
        ver.setObjectName("menuHint")
        bottom.addWidget(ver, 0, Qt.AlignVCenter)
        outer.addLayout(bottom)
        return w

    def _page_projects(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(34, 26, 34, 20)
        lay.setSpacing(12)

        head = QHBoxLayout()
        t = QLabel(tr("Projetos"))
        t.setObjectName("pageHeading")
        head.addWidget(t)
        head.addStretch(1)
        new_btn = QPushButton(tr("Novo projeto"))
        new_btn.setObjectName("homePrimary")
        new_btn.clicked.connect(self.newProject.emit)
        open_btn = QPushButton(tr("Abrir…"))
        open_btn.setObjectName("homeSecondary")
        open_btn.clicked.connect(self.openProject.emit)
        head.addWidget(new_btn)
        head.addWidget(open_btn)
        lay.addLayout(head)

        self.list_all = QListWidget()
        self.list_all.itemDoubleClicked.connect(self._open_item)
        lay.addWidget(self.list_all, 1)

        row = QHBoxLayout()
        for text, fn, primary in (("Abrir selecionado", self._open_selected, True),
                                  ("Remover da lista", self._remove_selected, False)):
            b = QPushButton(tr(text))
            if primary:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _page_tools(self) -> QWidget:
        """Tools: devkit SVS, definições e suplementos, em separadores."""
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(26, 20, 26, 18)
        lay.setSpacing(12)

        head = QLabel(tr("Ferramentas"))
        head.setObjectName("pageHeading")
        lay.addWidget(head)

        self.svss = SVSSTab()
        self.ext_tab = ExtTab()
        self.ext_tab.extChanged.connect(self._ext_changed)

        self.tools_tabs = QTabWidget()
        self.tools_tabs.setObjectName("tools")
        self.tools_tabs.addTab(self._scroll(self.svss), "SVS DevKit")
        self.tools_tabs.addTab(self._scroll(self._page_settings()), tr("Definições"))
        self.tools_tabs.addTab(self._scroll(self.ext_tab), tr("Suplementos"))
        lay.addWidget(self.tools_tabs, 1)
        return w

    @staticmethod
    def _scroll(w: QWidget) -> QScrollArea:
        """Área com scroll (o conteúdo dos separadores é alto: não deve aumentar a janela)."""
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setWidget(w)
        return sa

    def _page_settings(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 10, 6, 6)
        lay.setSpacing(14)
        g = QGroupBox(tr("Tema"))
        grid = QGridLayout(g)
        grid.setSpacing(14)
        self.theme_grid = grid
        self.cards = []
        for i, th in enumerate(theme.THEMES):
            c = ThemeCard(th)
            c.picked.connect(self._pick_theme)
            grid.addWidget(c, i // 3, i % 3)
            self.cards.append(c)
        lay.addWidget(g)
        g_ret = QGroupBox(tr("Retrato do cantor"))
        vr = QVBoxLayout(g_ret)
        self.cmb_portrait = QComboBox()
        self.cmb_portrait.addItem(tr("Sobre o piano roll"), "roll")
        self.cmb_portrait.addItem(tr("Painel lateral"), "panel")
        self.cmb_portrait.setCurrentIndex(max(0, self.cmb_portrait.findData(str(self.settings.get("portrait_mode") or "roll"))))
        self.cmb_portrait.activated.connect(self._portrait_mode)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Opacidade:")))
        self.sld_portrait = QSlider(Qt.Horizontal)
        self.sld_portrait.setRange(10, 100)
        self.sld_portrait.setValue(int(self.settings.get("portrait_opacity") or 100))
        self.sld_portrait.valueChanged.connect(self._portrait_opacity)
        self.lbl_portrait = QLabel(f"{self.sld_portrait.value()}%")
        self.lbl_portrait.setMinimumWidth(44)
        row.addWidget(self.sld_portrait, 1)
        row.addWidget(self.lbl_portrait)
        vr.addWidget(self.cmb_portrait)
        vr.addLayout(row)
        ret_hint = QLabel(tr("Com uma portrait PNG transparente, por trás aparece a cor do tema."))
        ret_hint.setObjectName("menuHint")
        ret_hint.setWordWrap(True)
        vr.addWidget(ret_hint)
        lay.addWidget(g_ret)
        g2 = QGroupBox(tr("Geral"))
        v = QVBoxLayout(g2)
        self.chk_splash = QCheckBox(tr("Mostrar splash screen ao iniciar"))
        self.chk_splash.setChecked(bool(self.settings.get("show_splash")))
        self.chk_splash.toggled.connect(lambda v: self.settings.set("show_splash", bool(v)))
        self.chk_anim = QCheckBox(tr("Animações (banner e transições)"))
        self.chk_anim.setChecked(bool(self.settings.get("animations")))
        self.chk_anim.toggled.connect(lambda v: self.settings.set("animations", bool(v)))
        self.lbl_default = QLabel()
        v.addWidget(self.chk_splash)
        v.addWidget(self.chk_anim)
        v.addWidget(self.lbl_default)
        lay.addWidget(g2)
        g3 = QGroupBox(tr("Idioma"))
        v3 = QVBoxLayout(g3)
        self.cmb_lang = QComboBox()
        for code, label in LANGUAGES:
            self.cmb_lang.addItem(label, code)
        self.set_language_choice(self.settings.get("language"))
        self.cmb_lang.activated.connect(lambda _: self.languageChanged.emit(self.cmb_lang.currentData()))
        hint = QLabel(tr("O idioma muda ao reiniciar o programa."))
        hint.setObjectName("menuHint")
        v3.addWidget(self.cmb_lang)
        v3.addWidget(hint)
        lay.addWidget(g3)
        g4 = QGroupBox(tr("Cache de renderização"))
        QVBoxLayout(g4).addWidget(CachePanel())
        lay.addWidget(g4)
        lay.addStretch(1)
        self.refresh_theme_cards()
        self.refresh_default_singer()
        return w

    # ------------------------------------------------------------- lógica
    def show_page(self, i: int):
        self.stack.setCurrentIndex(i)
        self.btn_back.setVisible(i != 0)      # o link de voltar só existe fora do menu
        if i == 3:
            self.ext_tab.refresh()
            self.refresh_default_singer()

    def _ext_changed(self):
        """Um suplemento foi ativado/desativado: repõe cantores, temas e avisa a janela."""
        self.singers.refresh()
        self.refresh_theme_cards()
        self.extChanged.emit()

    def set_language_choice(self, code: str):
        """Mostra o idioma escolhido na caixa (sem emitir sinal)."""
        self.cmb_lang.blockSignals(True)
        self.cmb_lang.setCurrentIndex(max(0, self.cmb_lang.findData(code)))
        self.cmb_lang.blockSignals(False)

    def set_can_resume(self, v: bool):
        self.btn_resume.setVisible(v)

    def refresh_recent(self):
        lst = self.list_all
        lst.clear()
        for path in self.settings.recent[:50]:
            name = os.path.splitext(os.path.basename(path))[0]
            ok = os.path.exists(path)
            it = QListWidgetItem(f"{name}\n{path}" + ("" if ok else "   " + tr("(não encontrado)")))
            it.setData(Qt.UserRole, path)
            lst.addItem(it)
        if not lst.count():
            empty = QListWidgetItem(tr("Ainda não há projetos recentes."))
            empty.setFlags(Qt.NoItemFlags)
            lst.addItem(empty)

    def _open_item(self, it):
        path = it.data(Qt.UserRole)
        if path:
            self.openRecent.emit(path)

    def _open_selected(self):
        it = self.list_all.currentItem()
        path = it.data(Qt.UserRole) if it else None
        if path:
            self.openRecent.emit(path)

    def _remove_selected(self):
        it = self.list_all.currentItem()
        path = it.data(Qt.UserRole) if it else None
        if path:
            self.settings.remove_recent(path)
            self.refresh_recent()

    def _pick_theme(self, theme_id: str):
        self.settings.set("theme", theme_id)
        theme.apply(QApplication.instance(), theme_id)

    def _portrait_mode(self):
        self.settings.set("portrait_mode", self.cmb_portrait.currentData())
        self.portraitOptsChanged.emit()

    def _portrait_opacity(self, v):
        self.lbl_portrait.setText(f"{int(v)}%")
        self.settings.set("portrait_opacity", int(v))
        self.portraitOptsChanged.emit()

    def refresh_theme_cards(self):
        if not hasattr(self, "cards"):
            return
        if len(self.cards) != len(theme.THEMES):   # um suplemento entrou ou saiu
            self._rebuild_theme_cards()
            return
        cur = theme.current().id
        for c in self.cards:
            c.setChecked(c.t.id == cur)
            c.update()

    def _rebuild_theme_cards(self):
        """Reconstrói a grelha de temas (os suplementos podem acrescentar ou remover temas)."""
        if not self.cards:
            return
        for c in self.cards:
            self.theme_grid.removeWidget(c)
            c.deleteLater()
        self.cards = []
        for i, th in enumerate(theme.THEMES):
            c = ThemeCard(th)
            c.picked.connect(self._pick_theme)
            self.theme_grid.addWidget(c, i // 3, i % 3)
            self.cards.append(c)
        self.refresh_theme_cards()

    def refresh_default_singer(self):
        sp = self.settings.get("default_singer")
        name = ""
        if sp:
            try:
                name = self.lib.info(sp)["name"]
            except Exception:  # noqa: BLE001
                name = os.path.basename(sp)
        if hasattr(self, "lbl_default"):
            self.lbl_default.setText(tr("Cantor padrão para novos projetos e faixas: {name}", name=name or "—"))

    def _singer(self, path: str):
        self.singerChosen.emit(path)
        self.refresh_default_singer()
