"""Aba Motor: escolher phonemizer, resampler e ajustar as transições."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QPlainTextEdit,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from core.engine import DEFAULT_ENGINE, merged
from core.i18n import tr
from core.phonemizers import PHONEMIZERS
from core.resamplers import RESAMPLERS, ExternalResampler, bundled_resampler
from ui.cache_panel import CachePanel


def _desc() -> QLabel:
    lb = QLabel()
    lb.setWordWrap(True)
    lb.setStyleSheet("color:#9aa0b0;")
    return lb


class EngineTab(QWidget):
    engineChanged = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        self._forced = ""      # motor imposto pelo cantor («engine=»): escolha bloqueada

        # ---- escolha de motores
        self.ph = QComboBox()
        for c in PHONEMIZERS.values():
            self.ph.addItem(tr(c.name), c.id)
        self.ph_desc = _desc()
        self.rs = QComboBox()
        for c in RESAMPLERS.values():
            self.rs.addItem(tr(c.name), c.id)
            if not c.available():   # dependência opcional em falta (ex.: pyworld): aparece, mas desativado
                item = self.rs.model().item(self.rs.count() - 1)
                item.setEnabled(False)
                item.setToolTip(tr(c.unavailable_hint))
        self.rs_desc = _desc()
        self.rs_locked = QLabel()
        self.rs_locked.setWordWrap(True)
        self.rs_locked.setStyleSheet("color:#ffb020;")
        self.rs_locked.setVisible(False)
        g_engine = QGroupBox(tr("Motores"))
        f = QFormLayout(g_engine)
        f.addRow(tr("Phonemizer:"), self.ph)
        f.addRow("", self.ph_desc)
        f.addRow(tr("Resampler:"), self.rs)
        f.addRow("", self.rs_desc)
        f.addRow("", self.rs_locked)

        # ---- aliases
        self.prefix = QLineEdit(); self.prefix.setPlaceholderText(tr("ex.: «- » ou vazio"))
        self.suffix = QLineEdit(); self.suffix.setPlaceholderText(tr("ex.: « A3» (bancos multi-pitch)"))
        g_alias = QGroupBox(tr("Aliases do voicebank"))
        f = QFormLayout(g_alias)
        f.addRow(tr("Prefixo:"), self.prefix)
        f.addRow(tr("Sufixo:"), self.suffix)

        # ---- transições e naturalidade (PSOLA e WORLD)
        self.porta = QSpinBox(minimum=0, maximum=400, suffix=" ms")
        self.gap = QSpinBox(minimum=0, maximum=300, suffix=" ms")
        self.hum = QDoubleSpinBox(minimum=0.0, maximum=1.0, singleStep=0.1, decimals=2)
        self.vdepth = QDoubleSpinBox(minimum=0, maximum=100, suffix=" cents")
        self.vrate = QDoubleSpinBox(minimum=1, maximum=12, singleStep=0.5, suffix=" Hz")
        self.vdelay = QSpinBox(minimum=0, maximum=2000, singleStep=50, suffix=" ms")
        self.level = QDoubleSpinBox(minimum=0.0, maximum=1.0, singleStep=0.1, decimals=2)
        self.g_trans = QGroupBox(tr("Transições e naturalidade"))
        f = QFormLayout(self.g_trans)
        f.addRow(tr("Portamento entre notas:"), self.porta)
        f.addRow(tr("Juntar notas com intervalo até:"), self.gap)
        f.addRow(tr("Humanização (0 = estável, 1 = viva):"), self.hum)
        f.addRow(tr("Vibrato – profundidade:"), self.vdepth)
        f.addRow(tr("Vibrato – velocidade:"), self.vrate)
        f.addRow(tr("Vibrato – atraso:"), self.vdelay)
        f.addRow(tr("Igualar volume entre amostras (0 = desligado):"), self.level)
        f.addRow("", QLabel(tr("O vibrato só existe no modo «por frases». Profundidade 0 = desligado.")))

        # ---- WORLD (pyworld): opções só deste motor
        self.w_f0 = QComboBox()
        for algo, label in (("yin", "Rápido (YIN do programa + StoneMask)"), ("dio", "DIO + StoneMask"),
                            ("harvest", "Harvest (mais preciso, mais lento)")):
            self.w_f0.addItem(tr(label), algo)
        self.w_breath = QSpinBox(minimum=0, maximum=200, singleStep=10, suffix=" %")
        self.w_formant = QDoubleSpinBox(minimum=-12.0, maximum=12.0, singleStep=0.5, decimals=1, suffix=" st")
        self.g_wd = QGroupBox("WORLD")
        f = QFormLayout(self.g_wd)
        w_hint = QLabel(tr("Só para os motores WORLD. A análise do pitch é feita uma vez por amostra e fica em "
                           "memória; o Harvest é o mais preciso mas a primeira renderização demora mais."))
        w_hint.setWordWrap(True)
        f.addRow(w_hint)
        f.addRow(tr("Análise do pitch:"), self.w_f0)
        f.addRow(tr("Respiração (100 % = original):"), self.w_breath)
        f.addRow(tr("Formantes (semitons):"), self.w_formant)

        # ---- resampler externo
        self.ext_path = QLineEdit()
        self.ext_path.setPlaceholderText(
            tr("vazio = usar o resampler.exe da pasta «resampler»") if bundled_resampler()
            else tr("caminho do resampler (.exe)"))
        browse = QPushButton(tr("Procurar…"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout(); row.addWidget(self.ext_path, 1); row.addWidget(browse)
        self.ext_flags = QLineEdit(); self.ext_flags.setPlaceholderText(tr("ex.: g-5 B30"))
        self.g_ext = QGroupBox(tr("Resampler externo"))
        f = QFormLayout(self.g_ext)
        f.addRow(tr("Programa:"), row)
        f.addRow("Flags:", self.ext_flags)
        self.use_cache = QCheckBox(tr("Guardar notas em cache (só renderiza o que mudou)"))
        self.threads = QSpinBox(minimum=0, maximum=32, specialValueText=tr("automático"))
        self.auto_render = QCheckBox(tr("Renderizar sozinho em segundo plano (o play fica quase instantâneo)"))
        f.addRow("", self.use_cache)
        f.addRow("", self.auto_render)
        f.addRow(tr("Resamplers em paralelo:"), self.threads)
        self.ds_speaker = QLineEdit()
        self.ds_speaker.setPlaceholderText(tr("vazio = primeiro speaker; ex.: ana:0.7, rui:0.3"))
        self.ds_lang = QLineEdit()
        self.ds_lang.setPlaceholderText(tr("vazio = automática; ex.: en, ja"))
        self.ds_steps = QSpinBox(minimum=1, maximum=200)
        self.ds_speedup = QSpinBox(minimum=1, maximum=200)
        self.ds_max_cons = QSpinBox(minimum=20, maximum=300, singleStep=10, suffix=" ms")
        self.ds_cons_scale = QSpinBox(minimum=25, maximum=200, singleStep=5, suffix=" %")
        self.ds_min_vowel = QSpinBox(minimum=0, maximum=400, singleStep=10, suffix=" ms", specialValueText=tr("desligado"))
        self.g_ds = QGroupBox("DiffSinger")
        f = QFormLayout(self.g_ds)
        f.addRow(tr("Speaker (mistura):"), self.ds_speaker)
        f.addRow(tr("Língua:"), self.ds_lang)
        f.addRow(tr("Passos de difusão:"), self.ds_steps)
        f.addRow(tr("Aceleração (speedup):"), self.ds_speedup)
        f.addRow(tr("Consoante máxima:"), self.ds_max_cons)
        f.addRow(tr("Duração das consoantes:"), self.ds_cons_scale)
        f.addRow(tr("Vogal mínima:"), self.ds_min_vowel)
        mvd_hint = QLabel(tr("As consoantes da nota seguinte começam antes dela e encurtam a vogal anterior; "
                             "isto limita quanto, para notas curtas e rápidas não ficarem cortadas."))
        mvd_hint.setWordWrap(True)
        f.addRow(mvd_hint)
        self.ds_variance = QCheckBox(tr("Usar modelos de variância (duração, pitch e parâmetros)"))
        self.ds_var_dur = QCheckBox(tr("Prever durações (modelo de duração)"))
        self.ds_var_pitch = QCheckBox(tr("Prever pitch (modelo de pitch)"))
        self.ds_var_params = QCheckBox(tr("Prever energia, respiração, voicing e tensão (modelo de variância)"))
        self.ds_pitch_expr = QSpinBox(minimum=0, maximum=100, suffix=" %")
        var_hint = QLabel(tr("Modelos de variância: só têm efeito em voicebanks com as pastas dsdur, dspitch e "
                             "dsvariance. Se um modelo falhar, a síntese continua sem ele."))
        var_hint.setWordWrap(True)
        f.addRow(var_hint)
        f.addRow("", self.ds_variance)
        f.addRow("", self.ds_var_dur)
        f.addRow("", self.ds_var_pitch)
        f.addRow(tr("Expressividade do pitch:"), self.ds_pitch_expr)
        f.addRow("", self.ds_var_params)
        self.nn_speedup = QSpinBox(minimum=1, maximum=100, specialValueText=tr("1 (todos os passos)"))
        self.nn_targets = QComboBox()
        self.nn_targets.addItem(tr("bap (aperiodicidade, recomendado)"), "bap")
        self.nn_targets.addItem(tr("mgc e bap (mais rápido)"), "all")
        self.nn_targets.addItem(tr("mgc (espetro)"), "mgc")
        self.nn_mgc_steps = QSpinBox(minimum=0, maximum=100, specialValueText=tr("0 (todos os passos)"))
        self.nn_cores = QSpinBox(minimum=0, maximum=128, specialValueText=tr("todos"))
        self.nn_threads = QSpinBox(minimum=0, maximum=128, specialValueText=tr("automático"))
        self.nn_parallel = QSpinBox(minimum=1, maximum=8)
        self.nn_style = QSpinBox(minimum=-12, maximum=12)
        self.nn_align_vowel = QCheckBox(tr("Vogal no início da nota (consoante antes da nota)"))
        self.nn_min_vowel = QSpinBox(minimum=0, maximum=400, singleStep=10, suffix=" ms", specialValueText=tr("desligado"))
        self.g_nn = QGroupBox("NNSVS / ENUNU")
        f = QFormLayout(self.g_nn)
        nn_hint = QLabel(tr("Só para cantores NNSVS/ENUNU. Mais aceleração = menos passos de difusão = render mais "
                            "rápido (e um pouco menos de qualidade). As frases em paralelo usam mais memória."))
        nn_hint.setWordWrap(True)
        f.addRow(nn_hint)
        f.addRow(tr("Aceleração dos passos (difusão):"), self.nn_speedup)
        f.addRow(tr("Aceleração aplicada a:"), self.nn_targets)
        f.addRow(tr("Passos da difusão do mgc:"), self.nn_mgc_steps)
        mgc_hint = QLabel(tr("5 = leggeri (como o N-Editor, ~20× mais rápido); 0 = qualidade máxima (todos os "
                             "passos do DDPM, mais lento). Só afeta o espetro (mgc), não a aperiodicidade."))
        mgc_hint.setWordWrap(True)
        f.addRow(mgc_hint)
        f.addRow(tr("Núcleos do processador:"), self.nn_cores)
        f.addRow(tr("Threads de cálculo:"), self.nn_threads)
        f.addRow(tr("Frases em paralelo:"), self.nn_parallel)
        f.addRow("", self.nn_align_vowel)
        f.addRow(tr("Vogal mínima:"), self.nn_min_vowel)
        mv_hint = QLabel(tr("Se o modelo der à vogal menos tempo do que isto, a consoante cede-lhe tempo "
                            "(a nota não muda de duração). Ajuda em notas curtas e rápidas."))
        mv_hint.setWordWrap(True)
        f.addRow(mv_hint)
        f.addRow(tr("Style shift:"), self.nn_style)
        self.ls_speaker = QLineEdit()
        self.ls_speaker.setPlaceholderText(tr("vazio = speaker padrão do voicebank (ou id/nome)"))
        self.g_ls = QGroupBox("LeapSinger")
        f = QFormLayout(self.g_ls)
        ls_hint = QLabel(tr("Só para cantores LeapSinger (formato OpenUtau). Deixe vazio para usar o speaker definido em leapsinger.yaml."))
        ls_hint.setWordWrap(True)
        f.addRow(ls_hint)
        f.addRow(tr("Speaker (ID ou nome):"), self.ls_speaker)
        self.user_dict = QPlainTextEdit()
        self.user_dict.setPlaceholderText(tr("uma por linha:  letra = fonemas   (ex.:  ka = k a   ou   hello = HH AH L OW)"))
        self.user_dict.setFixedHeight(110)
        self.g_dict = QGroupBox(tr("Fonemas e sílabas (todos os motores)"))
        f = QFormLayout(self.g_dict)
        d_hint = QLabel(tr("Dicionário do projeto: troca os fonemas de uma letra em todas as notas (UTAU, DiffSinger e "
                           "NNSVS). Os fonemas escritos numa nota (duplo clique) têm prioridade."))
        d_hint.setWordWrap(True)
        f.addRow(d_hint)
        f.addRow(self.user_dict)
        self.cache_panel = CachePanel()
        g_cache = QGroupBox(tr("Cache de renderização"))
        QVBoxLayout(g_cache).addWidget(self.cache_panel)

        inner = QWidget()
        lay = QVBoxLayout(inner)
        for g in (g_engine, g_alias, self.g_trans, self.g_wd, self.g_ext, self.g_ds, self.g_ls, self.g_nn, self.g_dict, g_cache):
            lay.addWidget(g)
        lay.addStretch(1)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(inner)
        scroll.setFrameShape(QScrollArea.NoFrame)
        top = QVBoxLayout(self)
        top.addWidget(scroll)

        for w in (self.ph, self.rs, self.w_f0, self.nn_targets):
            w.currentIndexChanged.connect(self._changed)
        for w in (self.porta, self.gap, self.hum, self.vdepth, self.vrate, self.vdelay, self.level, self.threads,
                  self.ds_steps, self.ds_speedup, self.ds_max_cons, self.ds_cons_scale, self.ds_min_vowel, self.ds_pitch_expr,
                  self.nn_speedup, self.nn_mgc_steps, self.nn_cores, self.nn_threads, self.nn_parallel, self.nn_style, self.nn_min_vowel,
                  self.w_breath, self.w_formant):
            w.valueChanged.connect(self._changed)
        for w in (self.prefix, self.suffix, self.ext_path, self.ext_flags, self.ds_speaker, self.ds_lang, self.ls_speaker):
            w.textChanged.connect(self._changed)
        self.use_cache.toggled.connect(self._changed)
        for w in (self.ds_variance, self.ds_var_dur, self.ds_var_pitch, self.ds_var_params):
            w.toggled.connect(self._changed)
        self.auto_render.toggled.connect(self._changed)
        self.nn_align_vowel.toggled.connect(self._changed)
        self.user_dict.textChanged.connect(self._changed)
        self.set_engine({})

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Resampler externo"), "",
                                           tr("Programas") + " (*.exe *);;" + tr("Todos") + " (*)")
        if f:
            self.ext_path.setText(f)

    def values(self) -> dict:
        return {
            "phonemizer": self.ph.currentData(), "resampler": self.rs.currentData(),
            "portamento_ms": self.porta.value(), "join_gap_ms": self.gap.value(),
            "vibrato_depth": self.vdepth.value(), "vibrato_rate": self.vrate.value(),
            "vibrato_delay_ms": self.vdelay.value(), "humanize": self.hum.value(),
            "level_match": self.level.value(),
            "world_f0": self.w_f0.currentData(), "world_breath": self.w_breath.value(),
            "world_formant": self.w_formant.value(),
            "alias_prefix": self.prefix.text(), "alias_suffix": self.suffix.text(),
            "external_path": self.ext_path.text().strip(), "external_flags": self.ext_flags.text(),
            "use_cache": self.use_cache.isChecked(), "threads": self.threads.value(),
            "auto_render": self.auto_render.isChecked(),
            "ds_speaker": self.ds_speaker.text().strip(), "ds_lang": self.ds_lang.text().strip(),
            "ls_speaker": self.ls_speaker.text().strip(),
            "ds_steps": self.ds_steps.value(), "ds_speedup": self.ds_speedup.value(), "ds_min_vowel": self.ds_min_vowel.value(), "ds_max_cons": self.ds_max_cons.value(), "ds_cons_scale": self.ds_cons_scale.value(),
            "ds_variance": self.ds_variance.isChecked(), "ds_var_dur": self.ds_var_dur.isChecked(), "ds_var_pitch": self.ds_var_pitch.isChecked(),
            "ds_var_params": self.ds_var_params.isChecked(), "ds_pitch_expr": self.ds_pitch_expr.value(),
            "nn_speedup": self.nn_speedup.value(), "nn_cores": self.nn_cores.value(),
            "nn_targets": self.nn_targets.currentData(), "nn_mgc_steps": self.nn_mgc_steps.value(),
            "nn_threads": self.nn_threads.value(), "nn_parallel": self.nn_parallel.value(),
            "nn_style": self.nn_style.value(), "nn_min_vowel": self.nn_min_vowel.value(), "nn_align_vowel": self.nn_align_vowel.isChecked(), "user_dict": self.user_dict.toPlainText(),
        }

    def set_engine(self, d: dict):
        """Carrega valores (de um projeto) sem emitir sinal."""
        o = merged(d)
        self._loading = True
        try:
            self.ph.setCurrentIndex(max(0, self.ph.findData(o["phonemizer"])))
            self.rs.setCurrentIndex(max(0, self.rs.findData(o["resampler"])))
            self.porta.setValue(int(o["portamento_ms"])); self.gap.setValue(int(o["join_gap_ms"]))
            self.hum.setValue(float(o["humanize"]))
            self.vdepth.setValue(float(o["vibrato_depth"])); self.vrate.setValue(float(o["vibrato_rate"]))
            self.vdelay.setValue(int(o["vibrato_delay_ms"]))
            self.level.setValue(float(o["level_match"]))
            self.w_f0.setCurrentIndex(max(0, self.w_f0.findData(o["world_f0"])))
            self.w_breath.setValue(int(o["world_breath"])); self.w_formant.setValue(float(o["world_formant"]))
            self.prefix.setText(o["alias_prefix"]); self.suffix.setText(o["alias_suffix"])
            self.ext_path.setText(o["external_path"]); self.ext_flags.setText(o["external_flags"])
            self.use_cache.setChecked(bool(o["use_cache"])); self.threads.setValue(int(o["threads"]))
            self.auto_render.setChecked(bool(o["auto_render"]))
            self.ds_speaker.setText(o["ds_speaker"]); self.ds_lang.setText(o["ds_lang"])
            self.ls_speaker.setText(str(o.get("ls_speaker", "")))
            self.ds_steps.setValue(int(o["ds_steps"])); self.ds_speedup.setValue(int(o["ds_speedup"])); self.ds_min_vowel.setValue(int(o["ds_min_vowel"])); self.ds_max_cons.setValue(int(o["ds_max_cons"])); self.ds_cons_scale.setValue(int(o["ds_cons_scale"]))
            self.ds_variance.setChecked(bool(o["ds_variance"]))
            self.ds_var_dur.setChecked(bool(o["ds_var_dur"])); self.ds_var_pitch.setChecked(bool(o["ds_var_pitch"]))
            self.ds_var_params.setChecked(bool(o["ds_var_params"])); self.ds_pitch_expr.setValue(int(o["ds_pitch_expr"]))
            self.nn_speedup.setValue(int(o["nn_speedup"])); self.nn_cores.setValue(int(o["nn_cores"]))
            self.nn_targets.setCurrentIndex(max(0, self.nn_targets.findData(str(o.get("nn_targets", "bap")))))
            self.nn_mgc_steps.setValue(int(o.get("nn_mgc_steps", 5)))
            self.nn_threads.setValue(int(o["nn_threads"])); self.nn_parallel.setValue(int(o["nn_parallel"]))
            self.nn_style.setValue(int(o["nn_style"]))
            self.nn_min_vowel.setValue(int(o["nn_min_vowel"]))
            self.nn_align_vowel.setChecked(bool(o["nn_align_vowel"]))
            self.user_dict.setPlainText(str(o["user_dict"]))
            if self._forced:   # o cantor impõe o motor: os valores do projeto não mandam nele
                i = self.rs.findData(self._forced)
                if i >= 0:
                    self.rs.setCurrentIndex(i)
        finally:
            self._loading = False
        self._refresh_ui()

    def forced(self) -> str:
        """Motor imposto pelo cantor da faixa atual («» = livre)."""
        return self._forced

    def set_forced(self, engine_id: str = "", label: str = ""):
        """Bloqueia (ou liberta) a escolha do resampler: o voicebank impõe o motor («engine=»)."""
        self._forced = engine_id if engine_id in RESAMPLERS else ""
        locked = bool(self._forced)
        if locked:
            i = self.rs.findData(self._forced)
            if i >= 0 and self.rs.currentIndex() != i:
                self._loading = True
                try:
                    self.rs.setCurrentIndex(i)
                finally:
                    self._loading = False
        self.rs.setEnabled(not locked)
        self.rs_locked.setVisible(locked)
        if locked:
            name = label or tr(RESAMPLERS[self._forced].name)
            self.rs_locked.setText(
                tr("O cantor da faixa impõe o motor {name} — a escolha está bloqueada "
                   "neste projeto.", name=name))
        self._refresh_ui()

    def _refresh_ui(self):
        self.ph_desc.setText(tr(PHONEMIZERS[self.ph.currentData()].description))
        rid = self.rs.currentData()
        cls = RESAMPLERS[rid]
        desc = tr(cls.description)
        if not cls.available():
            desc += "\n" + tr(cls.unavailable_hint)
        self.rs_desc.setText(desc)
        self.g_trans.setEnabled(rid.startswith(("psola", "world")))
        self.g_wd.setEnabled(rid.startswith("world"))
        self.g_ext.setEnabled(issubclass(cls, ExternalResampler))   # inclui resamplers de suplementos
        self.auto_render.setEnabled(self.use_cache.isChecked())   # sem cache não há onde guardar o que se adianta
        for w in (self.vdepth, self.vrate, self.vdelay):
            w.setEnabled(rid in ("psola_phrase", "world_phrase"))
        for w in (self.ds_var_dur, self.ds_var_pitch, self.ds_var_params, self.ds_pitch_expr):
            w.setEnabled(self.ds_variance.isChecked())      # o interruptor geral manda nos três modelos

    def _changed(self, *_):
        if self._loading:
            return
        self._refresh_ui()
        self.engineChanged.emit(self.values())
