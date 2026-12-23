from __future__ import annotations

import copy
import os
import sys

import numpy as np
from PySide6.QtCore import QEasingCurve, QProcess, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QInputDialog, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QProgressDialog, QStackedWidget, QVBoxLayout)
from scipy.io import wavfile

from core import engine
from core.resamplers import RESAMPLERS
from core.importers import IMPORT_EXTS, import_file
from core.i18n import LANGUAGES, tr, tr_in
from core.project import Project
from core.synth import SR, Synthesizer
from ui import theme
from ui.editor import EditorPage
from ui.about import AboutDialog
from ui.background import BackgroundRender
from ui.cache_panel import clear_cache, open_cache_folder
from ui.engine_tab import EngineTab
from ui.home import HomePage
from ui.splash import VERSION
from ui.whatsnew import WhatsNewDialog
from ui.worker import Worker

APP = "pip!Synthesizer"
PROJECT_FILTER = "pip!Synthesizer Project (*.chrproject)"
IMPORT_FILTER = "MIDI / UST / USTx (*.mid *.midi *.ust *.ustx)"


class EngineDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Motor de síntese (phonemizer / resampler)"))
        self.resize(680, 640)
        self.tab = EngineTab()
        lay = QVBoxLayout(self)
        lay.addWidget(self.tab)


class MainWindow(QMainWindow):
    def __init__(self, settings, library):
        super().__init__()
        self.settings, self.lib = settings, library
        self.project: Project | None = None
        self.path: str | None = None
        self.dirty = False
        self.banks: dict[str, tuple] = {}   # caminho do cantor -> (VoiceBank, Synthesizer)
        self._forced_engine = ""            # motor imposto pelo cantor da faixa atual («engine=»)
        self._workers: list[Worker] = []
        self._fade = None
        self._restart = False   # reiniciar depois de fechar (mudança de idioma)

        from ui.player import Player  # importado aqui: QtMultimedia só é preciso na janela
        self.player = Player(self)
        self.player.positionChanged.connect(lambda s: self.editor.set_position(s))
        self.player.finished.connect(lambda: self.editor.set_position(None))

        self.home = HomePage(settings, library)
        self.editor = EditorPage(library, settings)
        self.editor.portrait_provider = self._portrait
        self.stack = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.editor)
        self.setCentralWidget(self.stack)
        self.engine_dlg = EngineDialog(self)
        self.engine_dlg.tab.engineChanged.connect(self._engine_changed)
        self.editor.engine_sync = self._sync_forced_engine   # cantor que impõe o motor

        self.home.newProject.connect(self.new_project)
        self.home.openProject.connect(self.open_project)
        self.home.openRecent.connect(self.open_project)
        self.home.resume.connect(self.show_editor)
        self.home.singerChosen.connect(self._default_singer)
        self.home.languageChanged.connect(self._set_language)
        self.home.whatsNew.connect(self.show_whatsnew)
        self.home.portraitChanged.connect(lambda: self.editor._portrait())
        self.home.portraitOptsChanged.connect(self.editor.apply_portrait_options)
        self.home.extChanged.connect(self._ext_changed)
        self.editor.changed.connect(lambda: self._set_dirty(True))
        self.bg = BackgroundRender(self)             # renderização automática em segundo plano
        self.bg_label = QLabel()
        self.bg_label.setContentsMargins(8, 0, 8, 0)
        self.statusBar().addPermanentWidget(self.bg_label)
        self.bg.state.connect(self._bg_state)
        self.editor.changed.connect(self.bg.schedule)
        self.editor.playRequested.connect(self.toggle_play)
        self.editor.stopRequested.connect(self.stop)
        self.editor.rewindRequested.connect(self._rewind)

        self.setAcceptDrops(True)
        self.resize(1320, 840)
        self.setMinimumSize(1000, 640)
        self._menus()
        self._update_title()
        self.statusBar().showMessage(f"{APP} v{VERSION}")

    # ---------------------------------------------------------------- menus
    def _menus(self):
        def act(menu, text, fn, key=None):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False: fn())
            menu.addAction(a)
            return a
        m = self.menuBar().addMenu(tr("&Ficheiro"))
        act(m, tr("Menu principal"), self.show_home, "Ctrl+M")
        m.addSeparator()
        act(m, tr("Novo projeto"), self.new_project, "Ctrl+N")
        act(m, tr("Abrir…"), self.open_any, "Ctrl+O")
        act(m, tr("Importar MIDI / UST / USTx para este projeto…"), self.import_into_project, "Ctrl+I")
        self.recent_menu = m.addMenu(tr("Abrir recente"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        act(m, tr("Guardar"), self.save, "Ctrl+S")
        act(m, tr("Guardar como…"), self.save_as, "Ctrl+Shift+S")
        m.addSeparator()
        act(m, tr("Exportar WAV…"), self.export_wav, "Ctrl+Shift+E")
        m.addSeparator()
        act(m, tr("Sair"), self.close, "Ctrl+Q")
        e = self.menuBar().addMenu(tr("&Editar"))
        act(e, tr("Desfazer"), lambda: self.editor.roll.undo())
        act(e, tr("Limpar pitch da faixa"), lambda: self.editor.lane.clear())
        e.addSeparator()
        act(e, tr("Selecionar tudo"), lambda: self.editor.roll.select_all(), "Ctrl+A")
        act(e, tr("Copiar"), lambda: self.editor.roll.copy_selected(), "Ctrl+C")
        act(e, tr("Cortar"), lambda: self.editor.roll.cut_selected(), "Ctrl+X")
        act(e, tr("Colar"), lambda: self.editor.roll.paste(), "Ctrl+V")
        e.addSeparator()
        act(e, tr("Inserir letra…"), self._lyrics, "Ctrl+L")
        act(e, tr("Motor de síntese (phonemizer / resampler)…"), self._open_engine, "Ctrl+E")
        e.addSeparator()
        act(e, tr("Abrir pasta da cache"), open_cache_folder)
        act(e, tr("Limpar cache"), lambda: (clear_cache(self), self.engine_dlg.tab.cache_panel.refresh()))
        t = self.menuBar().addMenu(tr("&Faixa"))
        act(t, tr("Nova faixa"), lambda: self.editor.add_track(), "Ctrl+T")
        act(t, tr("Propriedades da faixa…"), lambda: self.editor.edit_track(self.editor.current), "F2")
        act(t, tr("Duplicar faixa"), lambda: self.editor.duplicate_track(self.editor.current))
        act(t, tr("Remover faixa"), lambda: self.editor.remove_track(self.editor.current))
        r = self.menuBar().addMenu(tr("&Reprodução"))
        act(r, tr("Reproduzir / parar"), self.toggle_play, "Space")
        act(r, tr("Voltar ao início"), self._rewind, "Home")
        v = self.menuBar().addMenu(tr("&Ver"))
        self.theme_menu = v.addMenu(tr("Tema"))
        self.theme_group = QActionGroup(self)
        self.theme_actions = {}
        for th in theme.THEMES:
            a = QAction(tr(th.label), self)
            a.setCheckable(True)
            a.triggered.connect(lambda _=False, i=th.id: self._set_theme(i))
            self.theme_group.addAction(a)
            self.theme_menu.addAction(a)
            self.theme_actions[th.id] = a
        theme.bus.changed.connect(self._sync_theme_menu)
        self._sync_theme_menu()
        lm = v.addMenu(tr("Idioma"))
        self.lang_group = QActionGroup(self)
        self.lang_actions = {}
        for code, label in LANGUAGES:
            a = QAction(label, self)
            a.setCheckable(True)
            a.triggered.connect(lambda _=False, c=code: self._set_language(c))
            self.lang_group.addAction(a)
            lm.addAction(a)
            self.lang_actions[code] = a
        self._sync_language_menu()
        h = self.menuBar().addMenu(tr("&Ajuda"))
        act(h, tr("O que há de &novo…"), self.show_whatsnew)
        act(h, tr("Sobre o {app}", app=APP), self._about)

    def _fill_recent(self):
        self.recent_menu.clear()
        recent = self.settings.recent
        if not recent:
            self.recent_menu.addAction(tr("(vazio)")).setEnabled(False)
        for p in recent[:10]:
            a = self.recent_menu.addAction(os.path.basename(p))
            a.triggered.connect(lambda _=False, p=p: self.open_project(p))

    def _set_theme(self, theme_id: str):
        self.settings.set("theme", theme_id)
        theme.apply(QApplication.instance(), theme_id)

    def _sync_theme_menu(self):
        a = self.theme_actions.get(theme.current().id)
        if a:
            a.setChecked(True)

    def _rebuild_theme_menu(self):
        """Volta a montar Ver → Tema (os suplementos podem ter acrescentado temas)."""
        self.theme_menu.clear()
        self.theme_actions = {}
        for th in theme.THEMES:
            a = QAction(tr(th.label), self)
            a.setCheckable(True)
            a.triggered.connect(lambda _=False, i=th.id: self._set_theme(i))
            self.theme_group.addAction(a)
            self.theme_menu.addAction(a)
            self.theme_actions[th.id] = a
        self._sync_theme_menu()

    def _rebuild_engine_tab(self):
        """Volta a montar a aba Motor (os suplementos podem ter acrescentado phonemizers/resamplers)."""
        old = self.engine_dlg.tab
        values = old.values()
        new = EngineTab()
        new.set_engine(values)
        new.engineChanged.connect(self._engine_changed)
        lay = self.engine_dlg.layout()
        if lay is not None:
            lay.replaceWidget(old, new)
        old.deleteLater()
        self.engine_dlg.tab = new

    def _ext_changed(self):
        """Suplemento ativado/desativado: motores novos, temas novos e cantores novos."""
        try:
            self._rebuild_engine_tab()
            self._rebuild_theme_menu()
            theme.apply(QApplication.instance(), theme.current().id)
            self.banks.clear()          # cantores novos/desaparecidos: reabrir à volta
            self.statusBar().showMessage(tr("Suplementos atualizados."), 4000)
        except Exception as e:  # noqa: BLE001  (nunca partir a janela por causa disto)
            self.statusBar().showMessage(tr("Erro ao atualizar suplementos: {e}", e=e), 8000)

    def _sync_language_menu(self):
        a = self.lang_actions.get(self.settings.get("language"))
        if a:
            a.setChecked(True)

    def _set_language(self, code: str):
        """Guarda o idioma e oferece reiniciar (a interface é montada uma única vez, ao arrancar)."""
        if code == self.settings.get("language"):
            return
        self.settings.set("language", code)
        self.home.set_language_choice(code)
        self._sync_language_menu()
        box = QMessageBox(self)  # a pergunta já vem no idioma escolhido
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(tr_in(code, "Idioma"))
        box.setText(tr_in(code, "O idioma muda ao reiniciar o programa."))
        b_now = box.addButton(tr_in(code, "Reiniciar agora"), QMessageBox.AcceptRole)
        box.addButton(tr_in(code, "Mais tarde"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_now:
            self._restart = True
            self.close()   # pergunta se há alterações por guardar; se cancelar, não reinicia

    def _relaunch(self):
        if getattr(sys, "frozen", False):
            prog, args = sys.executable, sys.argv[1:]
        else:
            main_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
            prog, args = sys.executable, [main_py] + sys.argv[1:]
        QProcess.startDetached(prog, args)

    def show_whatsnew(self):
        """Ajuda → O que há de novo (e botão na Home)."""
        WhatsNewDialog(VERSION, self).exec()
        self.settings.set("whatsnew_seen", VERSION)

    def maybe_show_whatsnew(self):
        """Abre as novidades uma única vez por versão, logo a seguir ao arranque."""
        if self.settings.get("whatsnew_seen") != VERSION:
            self.show_whatsnew()

    def _about(self):
        AboutDialog(APP, VERSION, self).exec()

    # ------------------------------------------------------------ navegação
    def show_home(self):
        self.home.set_can_resume(self.project is not None)
        self.home.refresh_recent()
        self.stack.setCurrentWidget(self.home)
        self._fade_in(self.home)

    def show_editor(self):
        if self.project is None:
            self.new_project()
            return
        self.stack.setCurrentWidget(self.editor)
        self._fade_in(self.editor)

    def _fade_in(self, w):
        if not self.settings.get("animations"):
            return
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        self._fade = QPropertyAnimation(eff, b"opacity", self)
        self._fade.setDuration(220)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutQuad)
        self._fade.finished.connect(lambda: w.setGraphicsEffect(None))
        self._fade.start()

    # ------------------------------------------------------------- projetos
    def _set_dirty(self, d: bool):
        self.dirty = d
        self._update_title()

    def _update_title(self):
        if self.project is None:
            self.setWindowTitle(APP)
            return
        name = os.path.basename(self.path) if self.path else self.project.name
        self.setWindowTitle(f"{'*' if self.dirty else ''}{name} — {APP}")

    def _maybe_save(self) -> bool:
        if not self.dirty or self.project is None:
            return True
        r = QMessageBox.question(self, tr("Alterações por guardar"), tr("Guardar o projeto atual?"),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def _adopt(self, project: Project, path: str | None):
        self.stop()
        self.project, self.path = project, path
        self.editor.set_project(project)
        self.engine_dlg.tab.set_engine(project.engine)
        self._set_dirty(False)
        self.home.set_can_resume(True)
        self.show_editor()
        self.bg.schedule()

    def new_project(self):
        if not self._maybe_save():
            return
        from ui.track_type_dialog import TrackTypeDialog
        from PySide6.QtWidgets import QDialog
        dlg = TrackTypeDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        track_type = dlg.selected_type()
        p = Project()
        p.tracks[0].track_type = track_type
        if track_type == "talk":
            p.tracks[0].name = tr("Fala 1")
            from core.project import Phrase
            p.tracks[0].phrases = [Phrase(text="")]
        sp = self.settings.get("default_singer")
        if sp:
            try:
                p.tracks[0].singer_name, p.tracks[0].singer_path = self.lib.info(sp)["name"], sp
            except Exception:  # noqa: BLE001
                pass
        self._adopt(p, None)

    def open_project(self, path=None):
        if not self._maybe_save():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr("Abrir projeto"), "", PROJECT_FILTER)
        if not path:
            return
        if path.lower().endswith(IMPORT_EXTS):  # .mid / .ust / .ustx abrem-se como projeto novo
            self._open_imported(path)
            return
        try:
            p = Project.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, tr("Erro ao abrir"), str(e))
            self.settings.remove_recent(path)
            self.home.refresh_recent()
            return
        for t in p.tracks:  # cantor movido? procura pelo nome na biblioteca
            if t.singer_path and not os.path.exists(t.singer_path) and t.singer_name:
                for lp in self.lib.paths:
                    try:
                        if self.lib.info(lp)["name"] == t.singer_name:
                            t.singer_path = lp
                            break
                    except Exception:  # noqa: BLE001
                        pass
        self.settings.add_recent(path)
        self._adopt(p, path)

    # ----------------------------------------------------------- MID / UST
    def open_any(self):
        """Ctrl+O: projeto .chrproject, MIDI (.mid), UTAU (.ust) ou OpenUtau (.ustx)."""
        flt = (f"{tr('Todos os suportados')} (*.chrproject *.mid *.midi *.ust *.ustx);;"
               f"{PROJECT_FILTER};;{IMPORT_FILTER}")
        path, _ = QFileDialog.getOpenFileName(self, tr("Abrir"), "", flt)
        if path:
            self.open_project(path)

    def _singer_for_new(self, tracks):
        sp = self.settings.get("default_singer")
        if not sp:
            return
        try:
            name = self.lib.info(sp)["name"]
        except Exception:  # noqa: BLE001
            return
        for t in tracks:
            t.singer_name, t.singer_path = name, sp

    def _report(self, res):
        msg = tr("{n} notas importadas.", n=res.notes)
        self.statusBar().showMessage(msg, 8000)
        if res.warnings:
            QMessageBox.information(self, tr("Importação"), msg + "\n\n" + "\n".join("• " + w for w in res.warnings))

    def _open_imported(self, path: str):
        try:
            res = import_file(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, tr("Erro ao importar"), str(e))
            return
        self._singer_for_new(res.project.tracks)
        self._adopt(res.project, None)   # projeto novo (sem caminho): «Guardar» pede o nome
        self._set_dirty(True)
        self._report(res)

    def import_into_project(self, path=None):
        """Acrescenta as faixas de um .mid/.ust/.ustx ao projeto aberto."""
        if self.project is None:
            self.open_any()
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr("Importar MIDI / UST / USTx"), "", IMPORT_FILTER)
        if not path:
            return
        try:
            res = import_file(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, tr("Erro ao importar"), str(e))
            return
        self._singer_for_new(res.project.tracks)
        empty = not any(t.notes for t in self.project.tracks)
        if empty:   # projeto vazio: substitui as faixas vazias e adota o tempo/compasso do ficheiro
            self.project.tracks = list(res.project.tracks)
            self.project.tempo = res.project.tempo
            self.project.beats_per_bar = res.project.beats_per_bar
            first_new = 0
        else:
            first_new = len(self.project.tracks)
            self.project.tracks.extend(res.project.tracks)
        self.editor.set_project(self.project)
        self.editor.select_track(min(first_new, len(self.project.tracks) - 1))
        self._set_dirty(True)
        self.show_editor()
        self._report(res)
        self.bg.schedule()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(IMPORT_EXTS + (".chrproject",))
                                          for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f.lower().endswith(IMPORT_EXTS + (".chrproject",)):
                self.open_project(f)
                break

    def save(self) -> bool:
        if self.project is None:
            return True
        if not self.path:
            return self.save_as()
        try:
            self.project.save(self.path)
        except OSError as e:
            QMessageBox.critical(self, tr("Erro ao guardar"), str(e))
            return False
        self.settings.add_recent(self.path)
        self._set_dirty(False)
        return True

    def save_as(self) -> bool:
        if self.project is None:
            return True
        f, _ = QFileDialog.getSaveFileName(self, tr("Guardar projeto"), "", PROJECT_FILTER)
        if not f:
            return False
        if not f.lower().endswith(".chrproject"):
            f += ".chrproject"
        self.path = f
        self.project.name = os.path.splitext(os.path.basename(f))[0]
        return self.save()

    def _engine_changed(self, opts: dict):
        if self.project is None:
            return
        if self._forced_engine:
            opts = {**opts, "resampler": self._forced_engine}   # o cantor manda, não o projeto
        self.project.engine = opts
        self.editor.refresh_engine_info()
        self._set_dirty(True)
        self.bg.schedule()

    def _forced_of(self, path: str | None) -> tuple[str, str]:
        """(id, nome) do motor que o cantor impõe («engine=»), ou ("", "") se for livre."""
        if not path:
            return "", ""
        eid = ""
        try:
            if path in self.banks:
                eid = str((getattr(self.banks[path][0], "meta", None) or {}).get("engine", ""))
            else:
                eid = str(self.lib.info(path).get("engine", "") or "")
        except Exception:  # noqa: BLE001
            return "", ""
        cls = RESAMPLERS.get(eid)
        return (eid, tr(cls.name)) if cls else ("", "")

    def _sync_forced_engine(self, path: str | None) -> str:
        """Bloqueia a escolha do resampler na aba Motor se o cantor impõe um motor."""
        eid, name = self._forced_of(path)
        self._forced_engine = eid
        dlg = getattr(self, "engine_dlg", None)
        if dlg is not None:
            dlg.tab.set_forced(eid, name)
        return eid

    def _open_engine(self):
        if self.project is None:
            return
        self.engine_dlg.tab.set_engine(self.project.engine)
        try:
            t = self.project.tracks[self.editor.current]
            path = t.singer_path
        except Exception:  # noqa: BLE001
            path = None
        self._sync_forced_engine(path)
        self.engine_dlg.show()
        self.engine_dlg.raise_()

    def _lyrics(self):
        if self.project is None:
            return
        text, ok = QInputDialog.getText(self, tr("Inserir letra"),
                                        tr("Sílabas separadas por espaço (uma por nota da faixa, por ordem):"),
                                        QLineEdit.Normal)
        if ok:
            self.editor.roll.insert_lyrics(text)

    # -------------------------------------------------------------- cantores
    def _default_singer(self, path: str):
        self.settings.set("default_singer", path)
        try:
            name = self.lib.info(path)["name"]
        except Exception:  # noqa: BLE001
            name = os.path.basename(path)
        self.statusBar().showMessage(tr("Cantor padrão: {name}", name=name), 6000)

    def _portrait(self, path: str):
        data = self.lib.image(path)          # imagem escolhida ou da pasta do voicebank
        if data:
            return data
        if path in self.banks:               # .chrvoice já aberto: imagem de dentro do ficheiro
            bank = self.banks[path][0]
            return getattr(bank, "image", None)
        return None

    def load_bank_silent(self, path: str, done):
        """Carrega um cantor em segundo plano, sem janelas (para a renderização automática). done(ok: bool)."""
        w = Worker(lambda progress=None: self.lib.open_bank(path, None))
        self._workers.append(w)

        def ok(bank):
            self._workers.remove(w)
            if path not in self.banks:
                self.banks[path] = (bank, None if getattr(bank, "kind", "") in ("diffsinger", "nnsvs") else Synthesizer(bank))
                self.editor._portrait()
            done(True)

        def fail(_msg):
            self._workers.remove(w)
            done(False)
        w.done.connect(ok)
        w.failed.connect(fail)
        w.start()

    def _bg_state(self, st: str, a: int, b: int, msg: str):
        """Indicador discreto na barra de estado: a renderização em segundo plano nunca abre janelas."""
        self.bg_label.setToolTip("")
        if st == "running":
            pct = int(100 * a / max(b, 1))
            self.bg_label.setText(tr("● A renderizar em segundo plano… {pct}%", pct=pct))
        elif st == "done":
            self.bg_label.setText(tr("✓ Renderização pronta"))
            token = object()
            self._bg_token = token
            QTimer.singleShot(4000, lambda: self.bg_label.clear() if getattr(self, "_bg_token", None) is token else None)
        elif st == "error":
            self.bg_label.setText(tr("⚠ A renderização em segundo plano falhou (carregue em play para ver o erro)"))
            self.bg_label.setToolTip(msg)
        else:
            self.bg_label.clear()

    def _ensure_banks(self, paths, then):
        """Carrega (em thread) os cantores em falta; pede palavra-passe se for preciso."""
        todo = [p for p in paths if p not in self.banks]
        if not todo:
            then()
            return
        path = todo[0]
        if not os.path.exists(path):
            QMessageBox.warning(self, tr("Cantor não encontrado"), tr("Não encontro:\n{path}", path=path))
            return
        pw = None
        info = self.lib.info(path)
        if info["protected"] and path not in self.lib.passwords:
            pw, ok = QInputDialog.getText(self, tr("Palavra-passe"),
                                          tr("Palavra-passe de «{name}»:", name=info["name"]),
                                          QLineEdit.Password)
            if not ok:
                return
        dlg = QProgressDialog(tr("A carregar «{name}»…", name=info["name"]), None, 0, 0, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.show()
        w = Worker(lambda progress=None: self.lib.open_bank(path, pw))
        self._workers.append(w)

        def done(bank):
            dlg.close()
            self._workers.remove(w)
            self.banks[path] = (bank, None if getattr(bank, "kind", "") in ("diffsinger", "nnsvs") else Synthesizer(bank))
            self.editor._portrait()
            self._ensure_banks(paths, then)

        def fail(msg):
            dlg.close()
            self._workers.remove(w)
            QMessageBox.critical(self, tr("Não foi possível abrir o cantor"), msg)
        w.done.connect(done)
        w.failed.connect(fail)
        w.start()

    # ------------------------------------------------------------ reprodução

    @staticmethod
    def _track_has_content(t) -> bool:
        if getattr(t, "track_type", "song") == "talk":
            return any(p.text.strip() for p in (t.phrases or []))
        return bool(t.notes)

    def _render(self, on_done, from_sec: float = 0.0):
        if self.project is None:
            return
        proj = self.project
        any_solo = any(t.solo for t in proj.tracks)
        audible = [t for t in proj.tracks if self._track_has_content(t) and not t.mute and (t.solo or not any_solo)]
        if not audible:
            self.statusBar().showMessage(tr("Não há conteúdo audível (faixas vazias ou silenciadas)."), 5000)
            return
        paths = sorted({t.singer_path for t in audible if t.singer_path})
        if not paths:
            QMessageBox.information(self, tr("Sem cantor"),
                                    tr("Atribua um cantor a uma faixa (duplo-clique na faixa → Cantor)."))
            return

        def go():
            self.bg.cancel()   # o play tem prioridade; o que o fundo já calculou fica na cache
            snapshot = copy.deepcopy(proj)
            banks = {p: self.banks[p] for p in paths if p in self.banks}
            # Sem janela modal: só mensagem na barra (o PC fica responsivo)
            self.statusBar().showMessage(tr("Esta parte ainda está a renderizar! Espera!"))
            self.bg_label.setText(tr("● Esta parte ainda está a renderizar! Espera!"))
            w = Worker(lambda progress=None: engine.render_project(snapshot, banks, progress, from_sec))
            self._workers.append(w)

            def on_prog(a, b):
                pct = int(100 * a / max(b, 1))
                self.bg_label.setText(tr("● Esta parte ainda está a renderizar! Espera! ({pct}%)", pct=pct))

            w.progress.connect(on_prog)

            def done(res):
                self._workers.remove(w)
                self.bg_label.clear()
                self.statusBar().clearMessage()
                self.bg.schedule()
                audio, missing, skipped = res
                on_done(audio)
                msgs = []
                if skipped:
                    msgs.append(tr("Sem cantor") + ": " + ", ".join(skipped))
                if missing:
                    msgs.append(tr("Sem alias no voicebank") + ": " + ", ".join(sorted(missing)[:10]))
                if msgs:
                    self.statusBar().showMessage(" • ".join(msgs), 9000)

            def fail(msg):
                self._workers.remove(w)
                self.bg_label.clear()
                self.statusBar().clearMessage()
                self.bg.schedule()
                QMessageBox.critical(self, tr("Erro na síntese"), msg)
            w.done.connect(done)
            w.failed.connect(fail)
            w.start()
        self._ensure_banks(paths, go)

    def _render_stream(self, from_sec: float = 0.0):
        """Renderiza em lotes de 20 notas e começa a tocar assim que o primeiro lote fica pronto."""
        if self.project is None:
            return
        proj = self.project
        any_solo = any(t.solo for t in proj.tracks)
        audible = [t for t in proj.tracks
                   if self._track_has_content(t) and not t.mute
                   and (t.solo or not any_solo)]
        if not audible:
            return
        paths = sorted({t.singer_path for t in audible if t.singer_path})
        if not paths:
            QMessageBox.information(self, tr("Sem cantor"),
                                    tr("Atribua um cantor a uma faixa (duplo-clique na faixa → Cantor)."))
            return

        def go():
            self.bg.cancel()
            snapshot = copy.deepcopy(proj)
            banks = {p: self.banks[p] for p in paths if p in self.banks}
            w = Worker(lambda progress=None, chunk_callback=None, cancel=None:
                       engine.render_project_chunks(snapshot, banks, progress, from_sec, 20,
                                                    chunk_callback, cancel))
            w.enable_chunks()
            self._workers.append(w)
            self._stream_worker = w
            self._stream_cursor = max(0.0, from_sec)
            self._stream_started = False
            self._stream_audio_seen = False

            def on_chunk(value):
                if self._stream_worker is not w or w.cancel_event.is_set():
                    return
                audio, start_sec = value
                if len(audio) == 0:
                    return
                if float(np.abs(audio).max()) >= 1e-4:
                    self._stream_audio_seen = True
                start_sec = max(0.0, float(start_sec))
                gap = max(0.0, start_sec - self._stream_cursor)
                if gap:
                    audio = np.vstack((np.zeros((int(round(gap * SR)), 2), dtype=np.float32),
                                       audio))
                if not self._stream_started:
                    err = self.player.play_streaming(audio, SR, self._stream_cursor)
                    if err:
                        w.stop()
                        QMessageBox.warning(self, tr("Sem saída de áudio"), err)
                        return
                    self._stream_started = True
                    self.bg_label.setText(tr("● A renderizar próximos lotes…"))
                else:
                    self.player.append_stream(audio, SR)
                duration = len(audio) / SR
                self._stream_cursor = max(self._stream_cursor, start_sec) + duration - gap

            w.chunk.connect(on_chunk)

            def done(res):
                self._workers.remove(w)
                if self._stream_worker is not w:
                    return
                self._stream_worker = None
                self.player.finish_stream()
                self.bg_label.clear()
                self.statusBar().clearMessage()
                self.bg.schedule()
                _audio, missing, skipped = res
                msgs = []
                if skipped:
                    msgs.append(tr("Sem cantor") + ": " + ", ".join(skipped))
                if missing:
                    msgs.append(tr("Sem alias no voicebank") + ": " + ", ".join(sorted(missing)[:10]))
                if not self._stream_audio_seen and not skipped:
                    QMessageBox.warning(self, tr("Áudio vazio"),
                                        tr("A síntese devolveu silêncio. Verifique se as letras/frases "
                                           "existem como alias no voicebank (aba Cantores)."))
                if msgs:
                    self.statusBar().showMessage(" • ".join(msgs), 9000)

            def fail(msg):
                self._workers.remove(w)
                if self._stream_worker is not w:
                    return
                self._stream_worker = None
                self.player.finish_stream()
                self.bg_label.clear()
                self.statusBar().clearMessage()
                QMessageBox.critical(self, tr("Erro na síntese"), msg)

            w.done.connect(done)
            w.failed.connect(fail)
            w.start()

        self._ensure_banks(paths, go)

    def toggle_play(self):
        if self.stack.currentWidget() is not self.editor:
            return
        worker = getattr(self, "_stream_worker", None)
        self.stop() if self.player.playing or (worker and worker.isRunning()) else self.play()

    def play(self):
        self.stop()
        t = self.project.tracks[self.editor.current] if self.project.tracks else None
        if t is not None and getattr(t, "track_type", "song") == "talk":
            start_sec = 0.0
            streaming = False
        else:
            start_sec = self.editor.roll.start_beat * 60.0 / self.project.tempo
            any_solo = any(track.solo for track in self.project.tracks)
            audible_talk = any(
                getattr(track, "track_type", "song") == "talk"
                and self._track_has_content(track)
                and not track.mute
                and (track.solo or not any_solo)
                for track in self.project.tracks
            )
            streaming = not audible_talk

        if streaming:
            self._render_stream(from_sec=start_sec)
            return

        def start(audio):
            a = audio[int(start_sec * SR):]
            if not len(a):
                return
            if float(np.abs(a).max()) < 1e-4:
                QMessageBox.warning(self, tr("Áudio vazio"),
                                    tr("A síntese devolveu silêncio. Verifique se as letras/frases "
                                       "existem como alias no voicebank (aba Cantores). "
                                       "Nas faixas de fala, experimente escrever em romaji separado por espaços "
                                       "(ex.: «o la mu n do»)."))
                return
            err = self.player.play(a, SR, start_sec)
            if err:
                QMessageBox.warning(self, tr("Sem saída de áudio"), err)
        self._render(start, from_sec=start_sec)   # não renderiza o que fica antes do ponto de play

    def stop(self):
        worker = getattr(self, "_stream_worker", None)
        if worker and worker.isRunning():
            self._stream_worker = None
            worker.cancel()
        if self.player.stop():
            self.editor.set_position(None)

    def _rewind(self):
        self.stop()
        self.editor.rewind()

    def export_wav(self):
        if self.project is None:
            return
        f, _ = QFileDialog.getSaveFileName(self, tr("Exportar WAV"), "", "WAV (*.wav)")
        if not f:
            return
        if not f.lower().endswith(".wav"):
            f += ".wav"
        self._render(lambda audio: wavfile.write(f, SR, (np.clip(audio, -1, 1) * 32767).astype(np.int16)))

    def closeEvent(self, e):
        if self._maybe_save():
            self.stop()
            self.bg.shutdown()
            e.accept()
            if self._restart:
                self._relaunch()
        else:
            self._restart = False
            e.ignore()
