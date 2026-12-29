"""Página do editor: transporte + faixas/arranjo + piano roll."""
from __future__ import annotations

import copy

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QVBoxLayout, QWidget)

from core.i18n import tr
from core.project import Project, Phrase
from ui import icons
from ui.phoneme_lane import PhonemeLane
from ui.piano_roll import PianoRoll
from ui.pitch_lane import PitchLane
from ui.talk_editor import TalkEditor
from ui.timeline import Arrangement, Ruler, TrackList
from ui.track_dialog import TrackDialog
from ui.splash import VERSION
from ui.transport import Portrait, TransportBar

class EditorPage(QWidget):
    changed = Signal()
    playRequested = Signal()
    stopRequested = Signal()
    rewindRequested = Signal()

    def __init__(self, library, settings, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.library, self.settings = library, settings
        self.project = Project()
        self.current = 0
        self.portrait_provider = lambda path: None
        self.engine_sync = lambda path: None   # main_window: bloqueia o motor se o cantor impõe

        self.transport = TransportBar()
        self.roll = PianoRoll(self.project)
        self.lane = PitchLane(self.roll)
        self.ph_lane = PhonemeLane(self.roll)
        self.ph_lane.setVisible(False)
        self.talk_editor = TalkEditor()
        self.talk_editor.setVisible(False)
        self.ruler = Ruler(self.roll)
        self.tracks = TrackList()
        self.arr = Arrangement(self.roll)

        content = QWidget()
        h = QHBoxLayout(content)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.tracks, 0, Qt.AlignTop)
        h.addWidget(self.arr, 1)
        self.area = QScrollArea()
        self.area.setWidget(content)
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        top = QWidget()
        v = QVBoxLayout(top)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.ruler)
        v.addWidget(self.area, 1)
        self.split = QSplitter(Qt.Vertical)
        self.split.addWidget(top)
        self.split.addWidget(self.roll)
        self.split.addWidget(self.ph_lane)
        self.split.addWidget(self.lane)
        self.split.addWidget(self.talk_editor)
        self.split.setSizes([190, 420, 70, 110, 0])
        self.split.setStretchFactor(1, 1)
        # ferramentas do piano roll: pincel, borracha e selecionar
        self.tool_buttons = {}
        self.roll_tool_buttons = []
        for tool, icon, label, tip in (("brush", "brush", "Pincel", "Pincel (B): criar e esticar notas"),
                                       ("erase", "eraser", "Borracha", "Borracha (E): clique ou arraste para apagar notas"),
                                       ("select", "cursor", "Selecionar", "Selecionar (V): clicar ou arrastar uma área")):
            b = QPushButton()
            b.setObjectName("toolbtn")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setToolTip(tr(tip))
            b.setAccessibleName(tr(label))
            b.setIconSize(QSize(18, 18))
            icons.bind(b, icon, on="#ffffff", size=18)
            b.clicked.connect(lambda _=False, t=tool: self.roll.set_tool(t))
            self.roll_tool_buttons.append(b)
            self.tool_buttons[tool] = b
        self.tool_buttons[self.roll.tool].setChecked(True)
        self.roll.toolChanged.connect(lambda t: self.tool_buttons[t].setChecked(True))
        self.btn_timing = QPushButton(" " + tr("Timing dos fonemas"))
        self.btn_timing.setCheckable(True)
        self.btn_timing.setText(" " + tr("Timing"))
        self.btn_timing.setFixedHeight(34)
        self.btn_timing.setObjectName("compactTool")
        self.btn_timing.setToolTip(tr("Mostrar e editar o timing das consoantes e vogais (P)"))
        self.btn_timing.toggled.connect(self.ph_lane.setVisible)
        # linhas de pitch por cima das notas + conversão VCV para CV
        self.btn_pitch_lines = QPushButton(" " + tr("Linhas de pitch"))
        self.btn_pitch_lines.setCheckable(True)
        self.btn_pitch_lines.setText(" " + tr("Pitch"))
        self.btn_pitch_lines.setFixedHeight(34)
        self.btn_pitch_lines.setObjectName("compactTool")
        self.btn_pitch_lines.setToolTip(tr("Mostrar as linhas de pitch da faixa por cima das notas"))
        self.btn_pitch_lines.toggled.connect(self.roll.set_show_pitch_lines)
        self.btn_vcv_to_cv = QPushButton(" " + tr("VCV → CV"))
        self.btn_vcv_to_cv.setFixedHeight(34)
        self.btn_vcv_to_cv.setObjectName("compactTool")
        self.btn_vcv_to_cv.setToolTip(tr("Converter as letras e fonemas desta faixa de VCV para CV"))
        self.btn_vcv_to_cv.clicked.connect(self._convert_vcv_to_cv)
        self.btn_kana_convert = QPushButton(" " + tr("Romaji / Kana"))
        self.btn_kana_convert.setFixedHeight(34)
        self.btn_kana_convert.setObjectName("compactTool")
        self.btn_kana_convert.setToolTip(tr("Converter as letras da faixa entre romaji e hiragana"))
        self.btn_kana_convert.clicked.connect(self._convert_roman_kana)
        hint = QLabel(tr("Pincel: clique/arraste cria e estica notas • Selecionar: clique ou arraste uma área • "
                         "Ctrl/Shift+clique: somar à seleção • ↑/↓: sobe/desce (Shift = oitava) • "
                         "duplo-clique: letra • botão direito: apagar • Ctrl+roda: zoom • "
                         "clique na régua: ponto de início"))
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8a90b0; font-size:9pt;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 6)
        lay.setSpacing(8)
        # coluna da direita: retrato do cantor (portrait.png / image= do character.txt)
        # fit=True → mostra a imagem INTEIRA dentro do retângulo; opacidade sempre 100%
        self.portrait = Portrait(196, 250, 16, fit=True, bg=True)
        self.singer_lbl = QLabel()
        self.singer_lbl.setAlignment(Qt.AlignCenter)
        self.singer_lbl.setWordWrap(True)
        self.side = QFrame()
        self.side.setObjectName("portraitpanel")
        self.side.setFixedWidth(222)
        sl = QVBoxLayout(self.side)
        sl.setContentsMargins(13, 13, 13, 13)
        sl.setSpacing(8)
        sl.addWidget(self.portrait, 0, Qt.AlignHCenter)
        sl.addWidget(self.singer_lbl)
        sl.addStretch(1)
        # retrato por cima do piano roll (Definições → Retrato do cantor); sem efeito nos cliques
        self.p_over = Portrait(200, 250, 14, fit=True, fixed=False, parent=self.roll.viewport())
        self.p_over.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.p_over.hide()
        self._on_roll = True
        self.roll.viewport().installEventFilter(self)
        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self.split, 1)
        body.addWidget(self.side)

        self.roll_toolbar = QFrame()
        self.roll_toolbar.setObjectName("rollToolbar")
        roll_tools = QHBoxLayout(self.roll_toolbar)
        roll_tools.setContentsMargins(10, 6, 10, 6)
        roll_tools.setSpacing(6)
        for b in self.roll_tool_buttons:
            roll_tools.addWidget(b)
        tool_divider = QFrame()
        tool_divider.setFrameShape(QFrame.VLine)
        tool_divider.setObjectName("rollDivider")
        tool_divider.setFixedWidth(1)
        roll_tools.addWidget(tool_divider)
        roll_label = QLabel(tr("PIANO ROLL"))
        roll_label.setObjectName("rollToolbarLabel")
        roll_tools.addWidget(roll_label)
        roll_tools.addStretch(1)
        roll_tools.addWidget(self.btn_timing)
        roll_tools.addWidget(self.btn_pitch_lines)
        roll_tools.addWidget(self.btn_vcv_to_cv)
        roll_tools.addWidget(self.btn_kana_convert)

        lay.addWidget(self.transport)
        lay.addWidget(self.roll_toolbar)
        lay.addLayout(body, 1)
        lay.addWidget(hint)

        self.transport.play.connect(self.playRequested.emit)
        self.transport.stop.connect(self.stopRequested.emit)
        self.transport.rewind.connect(self.rewindRequested.emit)
        self.transport.tempoChanged.connect(self._tempo)
        self.transport.snapChanged.connect(self._snap)
        self.transport.signatureChanged.connect(self._signature)
        self.tracks.trackSelected.connect(self.select_track)
        self.arr.trackSelected.connect(self.select_track)
        self.tracks.trackEdit.connect(self.edit_track)
        self.tracks.trackAdd.connect(self.add_track)
        self.tracks.trackRemove.connect(self.remove_track)
        self.tracks.trackDuplicate.connect(self.duplicate_track)
        self.tracks.changed.connect(self._modified)
        self.roll.changed.connect(self._modified)
        self.talk_editor.changed.connect(self._modified)
        self.talk_editor.playRequested.connect(self.playRequested.emit)
        self.talk_editor.sequenceRequested.connect(self._generate_talk_sequence)
        self.roll.timingToggled.connect(self.btn_timing.toggle)
        self.roll.viewChanged.connect(self._view)
        self.apply_portrait_options()
        self.set_project(self.project)

    # ------------------------------------------------------------ projeto
    def set_project(self, project: Project):
        self.project = project
        self.current = 0
        self.transport.set_tempo(project.tempo)
        self.transport.set_signature(project.beats_per_bar)
        self.roll.set_project(project, 0)
        self.refresh()

    def refresh(self):
        self.current = max(0, min(self.current, len(self.project.tracks) - 1))
        self.tracks.set_project(self.project, self.current)
        self.arr.set_project(self.project, self.current)
        self.roll.set_track(self.current)
        self._update_editor_mode()
        self._portrait()
        self._view()

    def _update_editor_mode(self):
        """Mostra piano roll (SONG) ou editor de frases (TALK) conforme o tipo da faixa atual."""
        t = self.project.tracks[self.current]
        is_talk = getattr(t, "track_type", "song") == "talk"

        self.roll.setVisible(not is_talk)
        self.lane.setVisible(not is_talk)
        self.ph_lane.setVisible(False if is_talk else self.btn_timing.isChecked())
        self.talk_editor.setVisible(is_talk)

        # Ferramentas do piano roll só fazem sentido em SONG
        for b in self.tool_buttons.values():
            b.setVisible(not is_talk)
        self.btn_timing.setVisible(not is_talk)
        self.btn_pitch_lines.setVisible(not is_talk)
        self.btn_vcv_to_cv.setVisible(not is_talk)
        self.btn_kana_convert.setVisible(not is_talk)
        self.roll_toolbar.setVisible(not is_talk)

        if is_talk:
            self.talk_editor.set_track(t)
            # Dar espaço ao editor de frases
            self.split.setSizes([120, 0, 0, 0, 500])
        else:
            self.talk_editor.set_track(None)
            self.split.setSizes([190, 420, 70, 110, 0])

    def _portrait(self):
        t = self.project.tracks[self.current]
        data = self.portrait_provider(t.singer_path) if t.singer_path else None
        self.portrait.set_image(data)
        self.p_over.set_image(data)
        self.p_over.setToolTip(t.singer_name or t.name)
        self.p_over.setVisible(bool(self._on_roll and data))
        self.singer_lbl.setText(t.singer_name or t.name)
        self.refresh_engine_info()
        self._place_overlay()

    def apply_portrait_options(self):
        """Definições → Retrato do cantor: modo (sobre o piano roll / painel) e opacidade."""
        try:
            mode = str(self.settings.get("portrait_mode") or "roll")
            op = int(self.settings.get("portrait_opacity") or 100)
        except Exception:  # noqa: BLE001
            mode, op = "roll", 100
        self._on_roll = mode != "panel"
        self.portrait.set_opacity(100)          # painel: sempre opacidade normal
        self.p_over.set_opacity(op)             # sobre o piano roll: opacidade à escolha do utilizador
        self.side.setVisible(not self._on_roll)
        self._portrait()
        self._place_overlay()

    def _place_overlay(self):
        """Encosta o retrato à margem direita da área do piano roll."""
        if not self._on_roll or self.p_over.isHidden():
            return
        vp = self.roll.viewport()
        w = min(200, max(140, vp.width() // 4))
        m = 8
        h = vp.height() - 2 * m
        if vp.width() < 260 or h < 60:
            return
        self.p_over.setGeometry(vp.width() - w - m, m, w, h)
        self.p_over.raise_()

    def eventFilter(self, obj, ev):
        try:
            if obj is self.roll.viewport() and ev.type() in (QEvent.Resize, QEvent.Show):
                self._place_overlay()
            return super().eventFilter(obj, ev)
        except RuntimeError:   # widgets já destruídos no encerramento
            return False

    def refresh_engine_info(self):
        """Caixa «Motor / Versão» da barra de topo: motor que vai cantar a faixa atual."""
        from core import engine as core_engine
        from core.resamplers import RESAMPLERS
        t = self.project.tracks[self.current]
        info = {}
        if t.singer_path:
            try:
                info = self.library.info(t.singer_path)
            except Exception:  # noqa: BLE001
                info = {}
        if info.get("nnsvs"):
            name = "NNSVS"
        elif info.get("leapsinger"):
            name = "LeapSinger"
        elif info.get("diffsinger"):
            name = "DiffSinger"
        else:
            eid = str(info.get("engine") or "")
            rid = eid if eid in RESAMPLERS else \
                {**core_engine.DEFAULT_ENGINE, **(self.project.engine or {})}.get("resampler", "")
            cls = RESAMPLERS.get(rid)
            name = tr(cls.name) if cls else str(rid)
            if eid in RESAMPLERS:
                name = tr("{name} (imposto pelo cantor)", name=name)
        self.transport.set_engine(name, VERSION)
        self.engine_sync(t.singer_path)

    def _view(self):
        self.ruler.update()
        self.lane.update()
        self.arr.update()

    def _modified(self):
        self.arr.update()
        self.changed.emit()

    # ------------------------------------------------------ conversão VCV -> CV
    def _convert_vcv_to_cv(self):
        """Converte o projeto inteiro de VCV para CV e permite desfazer."""
        t = self.project.tracks[self.current]
        if not t.notes:
            QMessageBox.information(self, tr("Converter VCV para CV"),
                                    tr("Esta faixa não tem notas."))
            return
        reply = QMessageBox.question(
            self,
            tr("Converter VCV para CV"),
            tr("Converter todas as faixas deste projeto de VCV para CV? "
               "O phonemizer será mudado para CV."),
        )
        if reply != QMessageBox.Yes:
            return
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QToolTip
        from core.phonemes import convert_vcv_project_to_cv
        self.roll._push_undo()
        changed = convert_vcv_project_to_cv(self.project)
        self.roll.changed.emit()          # repinta o piano roll (se as linhas estão ligadas) e a barra de pitch
        self.changed.emit()
        QToolTip.showText(self.btn_vcv_to_cv.mapToGlobal(QPoint(0, self.btn_vcv_to_cv.height())),
                          tr("Projeto convertido para CV. {n} alteração(ões).", n=changed),
                          self.btn_vcv_to_cv)

    def _convert_roman_kana(self):
        """Mostra Romaji→Hiragana / Hiragana→Romaji e converte a seleção ou a faixa."""
        menu = QMenu(self)
        a_to_kana = menu.addAction(tr("Romaji para hiragana"))
        a_to_romaji = menu.addAction(tr("Hiragana / katakana para romaji"))
        chosen = menu.exec(self.btn_kana_convert.mapToGlobal(
            self.btn_kana_convert.rect().bottomLeft()))
        if chosen is None:
            return

        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QToolTip
        from core.phonemizers import kana_to_romaji, romaji_to_hiragana

        direction = "romaji_to_hiragana" if chosen is a_to_kana else "kana_to_romaji"
        converter = romaji_to_hiragana if direction == "romaji_to_hiragana" else kana_to_romaji
        track = self.project.tracks[self.current]
        targets = list(self.roll.sel) if getattr(self.roll, "sel", None) else list(track.notes)
        if not targets:
            QMessageBox.information(self, tr("Romaji / Kana"),
                                    tr("Esta faixa não tem notas."))
            return

        self.roll._push_undo()
        changed = 0
        for note in targets:
            old = str(getattr(note, "lyric", "") or "")
            new = converter(old)
            if new != old:
                note.lyric = new
                changed += 1
        self.roll.changed.emit()
        self.changed.emit()
        QToolTip.showText(self.btn_kana_convert.mapToGlobal(
            QPoint(0, self.btn_kana_convert.height())),
            tr("Letras convertidas. {n} alteração(ões).", n=changed),
            self.btn_kana_convert)

    # ---------------------------------------------------------- transporte
    def _tempo(self, v):
        self.project.tempo = v
        self.set_position(None)
        self._view()
        self.changed.emit()

    def _snap(self, v):
        self.roll.snap = v

    def _signature(self, n):
        self.project.beats_per_bar = n
        self.roll._update_bars()
        self.roll.viewport().update()
        self._view()
        self.changed.emit()

    def set_position(self, sec: float | None):
        """Posição de reprodução em segundos (None = parado)."""
        if sec is None:
            self.roll.set_playhead(None)
            self.transport.set_time(self.roll.start_beat * 60.0 / self.project.tempo,
                                    self.roll.start_beat, self.project.beats_per_bar)
            return
        beat = sec * self.project.tempo / 60.0
        self.roll.set_playhead(beat)
        self.transport.set_time(sec, beat, self.project.beats_per_bar)

    def rewind(self):
        self.roll.set_start_beat(0.0)
        self.roll.horizontalScrollBar().setValue(0)

    # --------------------------------------------------------------- faixas
    def select_track(self, i: int):
        self.current = i
        self.tracks.set_project(self.project, i)
        self.arr.set_project(self.project, i)
        self.roll.set_track(i)
        self._update_editor_mode()
        self._portrait()

    def edit_track(self, i: int):
        t = self.project.tracks[i]
        dlg = TrackDialog(t, self.library, self)
        if dlg.exec():
            dlg.apply(t)
            self.refresh()
            self.changed.emit()


    def _generate_talk_sequence(self):
        """Converte frases TALK em notas na faixa (visíveis no arranjo)."""
        from core.talk import sync_notes_to_track
        if not self.project.tracks:
            return
        t = self.project.tracks[self.current]
        if getattr(t, "track_type", "song") != "talk":
            return
        sync_notes_to_track(t, tempo=self.project.tempo)
        self.refresh()
        self.changed.emit()

    def add_track(self):
        from ui.track_type_dialog import TrackTypeDialog
        from PySide6.QtWidgets import QDialog
        dlg = TrackTypeDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        track_type = dlg.selected_type()
        name, path = "", ""
        sp = self.settings.get("default_singer")
        if sp:
            try:
                name, path = self.library.info(sp)["name"], sp
            except Exception:  # noqa: BLE001
                pass
        t = self.project.new_track(name, path, track_type=track_type)
        if track_type == "talk":
            t.name = tr("Fala {n}", n=len(self.project.tracks))
            t.phrases = [Phrase(text="")]
        self.current = len(self.project.tracks) - 1
        self.refresh()
        self.changed.emit()

    def remove_track(self, i: int):
        if len(self.project.tracks) <= 1:
            QMessageBox.information(self, tr("Faixas"), tr("O projeto tem de ter pelo menos uma faixa."))
            return
        t = self.project.tracks[i]
        has_content = bool(t.notes) or (getattr(t, "track_type", "song") == "talk" and any(p.text.strip() for p in t.phrases))
        if has_content and QMessageBox.question(
            self, tr("Remover faixa"),
            tr("Remover «{name}» e o seu conteúdo?", name=t.name)
        ) != QMessageBox.Yes:
            return
        del self.project.tracks[i]
        self.current = min(i, len(self.project.tracks) - 1)
        self.refresh()
        self.changed.emit()

    def duplicate_track(self, i: int):
        t = copy.deepcopy(self.project.tracks[i])
        t.name += " " + tr("(cópia)")
        self.project.tracks.insert(i + 1, t)
        self.current = i + 1
        self.refresh()
        self.changed.emit()
