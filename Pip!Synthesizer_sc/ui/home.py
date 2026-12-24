"""Menu principal: início, projetos, cantores e definições (temas)."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QTextOption
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QSlider, QStackedWidget, QVBoxLayout, QWidget)

from core.i18n import LANGUAGES, tr
from ui import branding, icons, theme
from ui.cache_panel import CachePanel
from ui.ext_tab import ExtTab
from ui.singers_tab import SingersTab
from ui.svss_tab import SVSSTab
from ui.splash import VERSION


class Banner(QWidget):
    """Faixa colorida animada no topo do menu: logótipo da aplicação + boas-vindas."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setFixedHeight(170)
        self._t = 0.0
        self._timer = QTimer(self, interval=40)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        theme.bus.changed.connect(self.update)

    def _tick(self):
        if self.settings.get("animations") and self.isVisible():
            self._t += 0.04
            self.update()

    def paintEvent(self, _):
        th = theme.current()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(r, 20, 20)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(th.splash[0]))
        g.setColorAt(0.55, QColor(th.splash[1]))
        g.setColorAt(1, QColor(th.splash[2]))
        p.fillPath(path, QBrush(g))
        p.setClipPath(path)
        branding.paint_waves(p, QRectF(r.width() * 0.52, 22, r.width() * 0.44, r.height() - 44), self._t)
        p.setClipping(False)
        # texto de boas-vindas + logótipo (quebra de linha se a janela for estreita)
        tx = 30.0
        tw = max(200.0, r.width() * 0.52 - tx - 8)
        p.setPen(QColor("#ffffff"))
        f = QFont()
        f.setPixelSize(15)
        p.setFont(f)
        p.drawText(QRectF(tx, 20, tw, 24), Qt.AlignLeft | Qt.AlignVCenter, tr("Bem-vindo ao"))
        branding.paint_logo(p, QRectF(tx, 46, min(tw, 340.0), 70), white=True)
        f.setPixelSize(14)
        p.setFont(f)
        opt = QTextOption(Qt.AlignLeft | Qt.AlignTop)
        opt.setWrapMode(QTextOption.WordWrap)
        p.drawText(QRectF(tx, 124, tw, 40), tr("Cria, edita e dá voz às tuas músicas. • v{v}", v=VERSION), opt)


class LogoWidget(QWidget):
    """Logótipo da aplicação por cima do botão «Início» (nunca a imagem do banco de voz)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(150, 96)
        theme.bus.changed.connect(self.update)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        branding.paint_logo(p, QRectF(6, 10, 138, 40))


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

        nav = QFrame()
        nav.setObjectName("nav")
        nav.setFixedWidth(218)
        nl = QVBoxLayout(nav)
        nl.setContentsMargins(16, 16, 16, 14)
        nl.setSpacing(3)
        self.logo = LogoWidget()
        nl.addWidget(self.logo, 0, Qt.AlignHCenter)
        self.nav_buttons = []
        sections = {
            0: "TRABALHO",
            2: "CONTEÚDO",
            5: "SISTEMA",
        }
        for i, (icon, text) in enumerate((("home", "Início"), ("folder", "Projetos"),
                                          ("mic", "Cantores"), ("gift", "Suplementos"),
                                          ("sliders", "SVSS"),
                                          ("sliders", "Definições"))):
            if i in sections:
                label = QLabel(tr(sections[i]))
                label.setObjectName("homeSection")
                nl.addWidget(label)
                nl.addSpacing(2)
            b = QPushButton("  " + tr(text))
            b.setObjectName("nav")
            b.setIconSize(QSize(20, 20))
            icons.bind(b, icon, on="#ffffff", size=20)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(lambda _=False, k=i: self.show_page(k))
            nl.addWidget(b)
            self.nav_buttons.append(b)
        nl.addStretch(1)
        wn = QPushButton(tr("O que há de novo?"))
        wn.setFlat(True)
        wn.setCursor(Qt.PointingHandCursor)
        wn.setStyleSheet("color:#c9cdf0; font-size:9pt; text-decoration:underline; "
                         "border:none; background:transparent;")
        wn.clicked.connect(self.whatsNew.emit)
        nl.addWidget(wn, 0, Qt.AlignHCenter)
        ver = QLabel(f"pip!Synthesizer v{VERSION}")
        ver.setStyleSheet("color:#8a90b0; font-size:9pt;")
        nl.addWidget(ver, 0, Qt.AlignHCenter)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_start())
        self.stack.addWidget(self._page_projects())
        self.singers = SingersTab(library, use_label=tr("Definir como cantor padrão"))
        self.singers.singerChosen.connect(self._singer)
        self.singers.portraitChanged.connect(self.portraitChanged.emit)
        self.stack.addWidget(self.singers)
        self.ext_tab = ExtTab()
        self.ext_tab.extChanged.connect(self._ext_changed)
        self.stack.addWidget(self.ext_tab)
        self.svss = SVSSTab()
        self.stack.addWidget(self.svss)
        self.stack.addWidget(self._page_settings())

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(nav)
        lay.addWidget(self.stack, 1)
        theme.bus.changed.connect(self.refresh_theme_cards)
        self.show_page(0)
        self.refresh_recent()

    # -------------------------------------------------------------- páginas
    def _page_start(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(34, 28, 34, 24)
        lay.setSpacing(18)

        header = QHBoxLayout()
        title_block = QVBoxLayout()
        eyebrow = QLabel(tr("ÁREA DE TRABALHO"))
        eyebrow.setObjectName("homeEyebrow")
        title = QLabel(tr("Início"))
        title.setObjectName("homeTitle")
        title_block.addWidget(eyebrow)
        title_block.addWidget(title)
        header.addLayout(title_block)
        header.addStretch(1)
        lay.addLayout(header)

        hero = QFrame()
        hero.setObjectName("homeHero")
        hero.setFixedHeight(164)
        hero_lay = QHBoxLayout(hero)
        hero_lay.setContentsMargins(28, 22, 28, 22)
        hero_lay.setSpacing(28)
        hero_text = QVBoxLayout()
        hero_text.setSpacing(8)
        hero_title = QLabel(tr("Começar uma nova música"))
        hero_title.setObjectName("homeHeroTitle")
        hero_sub = QLabel(tr("Cria um projeto vazio e escolhe o cantor e o motor no editor."))
        hero_sub.setObjectName("homeMuted")
        hero_sub.setWordWrap(True)
        hero_text.addWidget(hero_title)
        hero_text.addWidget(hero_sub)
        hero_text.addStretch(1)
        hero_actions = QHBoxLayout()
        hero_actions.setSpacing(10)
        new_btn = QPushButton(tr("Novo projeto"))
        new_btn.setObjectName("homePrimary")
        new_btn.clicked.connect(self.newProject.emit)
        open_btn = QPushButton(tr("Abrir projeto…"))
        open_btn.setObjectName("homeSecondary")
        open_btn.clicked.connect(self.openProject.emit)
        hero_actions.addWidget(new_btn)
        hero_actions.addWidget(open_btn)
        hero_text.addLayout(hero_actions)
        hero_lay.addLayout(hero_text, 1)
        hero_lay.addStretch(0)
        lay.addWidget(hero)

        body = QHBoxLayout()
        body.setSpacing(18)

        recent = QFrame()
        recent.setObjectName("homePanel")
        recent_lay = QVBoxLayout(recent)
        recent_lay.setContentsMargins(18, 16, 18, 14)
        recent_head = QHBoxLayout()
        recent_title = QLabel(tr("Retomar"))
        recent_title.setStyleSheet("font-size:13pt; font-weight:700;")
        recent_head.addWidget(recent_title)
        recent_head.addStretch(1)
        all_btn = QPushButton(tr("Ver todos"))
        all_btn.setObjectName("homeText")
        all_btn.clicked.connect(lambda: self.show_page(1))
        recent_head.addWidget(all_btn)
        recent_lay.addLayout(recent_head)
        self.list_small = QListWidget()
        self.list_small.setObjectName("recentList")
        self.list_small.itemDoubleClicked.connect(self._open_item)
        recent_lay.addWidget(self.list_small, 1)

        side = QFrame()
        side.setObjectName("homePanel")
        side.setFixedWidth(270)
        side_lay = QVBoxLayout(side)
        side_lay.setContentsMargins(18, 16, 18, 16)
        side_lay.setSpacing(10)
        side_title = QLabel(tr("Atalhos"))
        side_title.setStyleSheet("font-size:13pt; font-weight:700;")
        side_lay.addWidget(side_title)
        self.lbl_start_default = QLabel()
        self.lbl_start_default.setObjectName("homeMuted")
        self.lbl_start_default.setWordWrap(True)
        self.lbl_start_default.setMinimumHeight(48)
        side_lay.addWidget(self.lbl_start_default)
        singer_btn = QPushButton(tr("Escolher cantor"))
        singer_btn.setObjectName("homeSecondary")
        singer_btn.clicked.connect(lambda: self.show_page(2))
        side_lay.addWidget(singer_btn)
        self.btn_resume = QPushButton(tr("Continuar a editar"))
        self.btn_resume.setObjectName("homePrimary")
        self.btn_resume.clicked.connect(self.resume.emit)
        self.btn_resume.hide()
        side_lay.addWidget(self.btn_resume)
        side_lay.addSpacing(6)
        divider = QFrame()
        divider.setObjectName("homeDivider")
        divider.setFixedHeight(1)
        side_lay.addWidget(divider)
        tip = QLabel(tr("Dica: usa Espaço para reproduzir ou parar."))
        tip.setObjectName("homeMuted")
        tip.setWordWrap(True)
        side_lay.addWidget(tip)
        side_lay.addStretch(1)

        body.addWidget(recent, 1)
        body.addWidget(side)
        lay.addLayout(body, 1)

        self.refresh_default_singer()
        return w

    def _page_projects(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(26, 22, 26, 18)
        t = QLabel(tr("Projetos"))
        t.setStyleSheet("font-size:18pt; font-weight:700;")
        lay.addWidget(t)
        self.list_all = QListWidget()
        self.list_all.itemDoubleClicked.connect(self._open_item)
        lay.addWidget(self.list_all, 1)
        row = QHBoxLayout()
        for icon, text, fn, primary in (("plus", "Novo", self.newProject.emit, False),
                                        ("folder_open", "Procurar…", self.openProject.emit, False),
                                        (None, "Abrir selecionado", self._open_selected, True),
                                        (None, "Remover da lista", self._remove_selected, False)):
            b = QPushButton(tr(text))
            if icon:
                b.setIconSize(QSize(16, 16))
                icons.bind(b, icon, on="#ffffff", size=16)
            if primary:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _page_settings(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(14)
        t = QLabel(tr("Definições"))
        t.setStyleSheet("font-size:18pt; font-weight:700;")
        lay.addWidget(t)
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
        ret_hint.setStyleSheet("color:#8a90b0;")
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
        hint.setStyleSheet("color:#8a90b0;")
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
        self.nav_buttons[i].setChecked(True)
        if i == 3:
            self.ext_tab.refresh()
        elif i == 5:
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
        for lst, limit in ((self.list_small, 5), (self.list_all, 50)):
            lst.clear()
            for path in self.settings.recent[:limit]:
                name = os.path.splitext(os.path.basename(path))[0]
                ok = os.path.exists(path)
                it = QListWidgetItem(f"{name}\n{path}" + ("" if ok else "   " + tr("(não encontrado)")))
                it.setData(Qt.UserRole, path)
                lst.addItem(it)

    def _open_item(self, it):
        self.openRecent.emit(it.data(Qt.UserRole))

    def _open_selected(self):
        it = self.list_all.currentItem()
        if it:
            self.openRecent.emit(it.data(Qt.UserRole))

    def _remove_selected(self):
        it = self.list_all.currentItem()
        if it:
            self.settings.remove_recent(it.data(Qt.UserRole))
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
        text = tr("Cantor padrão: {name}", name=name or "—")
        if hasattr(self, "lbl_start_default"):
            self.lbl_start_default.setText(text)
        if hasattr(self, "lbl_default"):
            self.lbl_default.setText(tr("Cantor padrão para novos projetos e faixas: {name}", name=name or "—"))

    def _singer(self, path: str):
        self.singerChosen.emit(path)
        self.refresh_default_singer()
