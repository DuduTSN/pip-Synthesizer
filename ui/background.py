"""Renderização automática em segundo plano.

Depois de cada alteração ao projeto (notas, tempo, cantor, motor…) espera um instante, e então enche as caches
(frases DiffSinger/NNSVS e notas do resampler externo) com baixa prioridade, **por partes**:
começa pelo que está à frente do cursor, processa poucas frases de cada vez e pausa entre elas para o PC
não congelar. Quando uma janela acaba, agenda a seguinte. Se o projeto mudar a meio, o trabalho antigo é
cancelado (no fim da frase/nota em curso) e recomeça. Só aproveita a cache do que não mudou.
"""
from __future__ import annotations

import copy
import os
import threading

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from core import engine
from core.diffsinger import Cancelled
from core.engine import merged

DEBOUNCE_MS = 1500   # espera que o utilizador pare de editar antes de começar
WINDOW_SEC = 20.0    # segundos de música por “onda” de pré-render
MAX_UNITS = 3        # frases novas por onda (evita picos de CPU/RAM)
CONTINUE_MS = 400    # pausa entre ondas


class _Job(QThread):
    progress = Signal(int, int)
    ok = Signal(bool)   # True = ainda há mais partes a renderizar
    failed = Signal(str)

    def __init__(self, project, banks, first_sec, parent=None):
        super().__init__(parent)
        self.project, self.banks, self.first_sec = project, banks, first_sec
        self.cancel = threading.Event()
        self.error = ""
        self.more = False

    def run(self):
        try:
            _n, more = engine.prerender_project(
                self.project, self.banks, lambda a, b: self.progress.emit(a, b),
                self.cancel, self.first_sec, window_sec=WINDOW_SEC, max_units=MAX_UNITS)
            self.more = bool(more)
            if not self.cancel.is_set():
                self.ok.emit(self.more)
        except Cancelled:
            pass
        except Exception as e:  # noqa: BLE001  erros aqui nunca interrompem o utilizador: só aparecem na barra
            self.error = f"{type(e).__name__}: {e}"
            self.failed.emit(self.error)


class BackgroundRender(QObject):
    """state(estado, a, b, mensagem): estado = idle | running | done | error."""
    state = Signal(str, int, int, str)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self._job: _Job | None = None
        self._again = False
        self._result = ("idle", "")
        self._loading: set[str] = set()
        self._last_error = ""
        self._wave_off = 0.0   # deslocamento da janela temporal (segundos) após o cursor
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self._fire)

    # -------------------------------------------------------------- controlo
    def enabled(self) -> bool:
        p = self.win.project
        if p is None:
            return False
        o = merged(p.engine)
        return bool(o.get("auto_render", True)) and bool(o.get("use_cache", True))

    def schedule(self, *_):
        """O projeto mudou: (re)começa a contagem e cancela o trabalho que já ficou desatualizado."""
        if not self.enabled():
            self.cancel()
            self.state.emit("idle", 0, 0, "")
            return
        self._last_error = ""
        self._wave_off = 0.0   # nova edição: volta a priorizar o cursor
        if self._job is not None:
            self._job.cancel.set()
        self._timer.start()

    def cancel(self):
        self._timer.stop()
        self._again = False
        if self._job is not None:
            self._job.cancel.set()

    def shutdown(self):
        """Ao fechar o programa: pára e espera (poucos segundos) que a frase em curso acabe."""
        self.cancel()
        job = self._job
        if job is not None:
            job.wait(15000)

    # ---------------------------------------------------------------- arranque
    def _fire(self):
        if self._job is not None:      # ainda a acabar a frase anterior (o modelo não se interrompe a meio)
            self._again = True
            return
        self._start()

    def _audible_paths(self, proj) -> list[str]:
        any_solo = any(t.solo for t in proj.tracks)
        def _has(t):
            if getattr(t, "track_type", "song") == "talk":
                return any(p.text.strip() for p in (t.phrases or []))
            return bool(t.notes)
        audible = [t for t in proj.tracks if _has(t) and not t.mute and (t.solo or not any_solo)]
        return sorted({t.singer_path for t in audible if t.singer_path})

    def _start(self):
        win, proj = self.win, self.win.project
        if proj is None or not self.enabled():
            self.state.emit("idle", 0, 0, "")
            return
        banks = {}
        for p in self._audible_paths(proj):
            if p in win.banks:
                banks[p] = win.banks[p]
            else:
                self._load(p)
        if not banks:
            self.state.emit("idle", 0, 0, "")
            return
        cursor_sec = win.editor.roll.start_beat * 60.0 / proj.tempo
        first_sec = max(0.0, cursor_sec + self._wave_off)
        job = _Job(copy.deepcopy(proj), banks, first_sec, self)
        job.progress.connect(self._on_progress)
        job.ok.connect(self._on_ok)
        job.failed.connect(self._on_failed)
        job.finished.connect(self._on_finished)
        self._job = job
        self._result = ("idle", "")
        self.state.emit("running", 0, 1, "")
        job.start(QThread.LowPriority)

    def _load(self, path: str):
        """Carrega em silêncio um cantor ainda fechado (nunca pede palavra-passe nem mostra janelas)."""
        win = self.win
        if path in self._loading or not os.path.exists(path):
            return
        try:
            info = win.lib.info(path)
        except Exception:  # noqa: BLE001
            return
        if info["protected"] and path not in win.lib.passwords:
            return   # só depois de o utilizador a introduzir (ao carregar em play)
        self._loading.add(path)

        def done(ok):
            self._loading.discard(path)
            if ok:
                self.schedule()
        win.load_bank_silent(path, done)

    # ------------------------------------------------------------- resultados
    def _on_progress(self, a: int, b: int):
        self.state.emit("running", a, b, "")

    def _on_ok(self, more: bool = False):
        self._result = ("more", "") if more else ("done", "")

    def _on_failed(self, msg: str):
        self._result = ("error", msg)

    def _on_finished(self):
        job, self._job = self._job, None
        if job is not None:
            job.deleteLater()
        if self._again:
            self._again = False
            self._start()
            return
        if self._timer.isActive():     # há alterações novas à espera: vai recomeçar
            self.state.emit("running", 0, 1, "")
            return
        st, msg = self._result
        if st == "error":
            self._last_error = msg
            self.state.emit(st, 0, 0, msg)
            return
        if st == "more":
            # Ainda há partes por renderizar: avança a janela e agenda a próxima onda
            self._wave_off += WINDOW_SEC * 0.75
            self.state.emit("running", 0, 1, "")
            QTimer.singleShot(CONTINUE_MS, self._start)
            return
        self._wave_off = 0.0
        self.state.emit(st, 0, 0, msg)
