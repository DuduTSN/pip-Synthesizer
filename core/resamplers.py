"""Resamplers: transformam segmentos (amostra + tempo + pitch) em áudio.

 * external     – chama um resampler.exe compatível com o UTAU (o programa não inclui nenhum: caminho
                  próprio ou pasta «resampler»).
 * psola_phrase – (por omissão) PSOLA por frases (experimental): as notas ligadas partilham as mesmas marcas
                  de pitch e a mesma curva de pitch (portamento + vibrato + variação natural),
                  por isso as transições são contínuas e em fase.
 * psola_note   – PSOLA nota a nota, com crossfade de áudio (modo clássico, estilo UTAU).
"""
from __future__ import annotations

import hashlib
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from math import gcd

import numpy as np
from scipy.signal import resample_poly

from core import cache
from core import pitchcurve as pc
from core.i18n import tr
from core.phonemizers import Segment
from core.synth import FRAME_MS, SR, Synthesizer, humanize_curve, midi_to_hz

MIN_OV = 0.015  # s – overlap mínimo entre notas ligadas
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# ids antigos → equivalente novo (vazio: os ids world_* voltaram a ser o motor WORLD, ver core/world_engine.py)
LEGACY_IDS: dict[str, str] = {}

BUNDLED_NAME = "resampler.exe"


MIN_NOTE_MS = 60  # duração mínima pedida ao resampler externo


def bundled_resampler() -> str:
    """Caminho do resampler.exe que vai junto com o programa (pasta «resampler»), se existir."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "resampler", BUNDLED_NAME)
    return path if os.path.isfile(path) else ""


def _smooth(n: int) -> np.ndarray:
    t = np.linspace(0.0, 1.0, max(n, 0), dtype=np.float32)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------ planeamento
@dataclass
class Plan:
    seg: Segment
    pre: float = 0.0
    ov: float = 0.0
    scale: float = 1.0
    start_t: float = 0.0
    end_t: float = 0.0
    joined_prev: bool = False
    joined_next: bool = False
    fade_in: float = 0.003
    fade_out: float = 0.010


def make_plan(segments: list[Segment], join_gap: float) -> list[Plan]:
    """Calcula onde cada amostra começa/acaba (preutterance, overlap) e quais se ligam."""
    n = len(segments)
    jn = [i + 1 < n and segments[i + 1].start <= segments[i].end + join_gap for i in range(n)]
    plans: list[Plan] = []
    for i, s in enumerate(segments):
        e = s.entry
        c = min(max(float(getattr(s, "cons", 1.0) or 1.0), 0.25), 4.0)   # controlo da consonante por nota
        pre, ov, scale = e.preutter / 1000.0 * c, e.overlap / 1000.0 * c, c
        jp = i > 0 and jn[i - 1]
        if jp:
            limit = max((s.start - segments[i - 1].start) * 0.9, 0.02)
            if pre > limit:  # nota anterior curta: encolhe preutterance/overlap/consoante
                f = limit / pre
                scale *= f
                pre, ov = pre * f, ov * f
            ov = max(ov, MIN_OV)
        plans.append(Plan(s, pre=pre, ov=ov, scale=scale, start_t=s.start - pre,
                          joined_prev=jp, joined_next=jn[i], fade_in=ov if jp else 0.003))
    for i, p in enumerate(plans):
        end_t, fo = p.seg.end, 0.010
        if p.joined_next:
            q = plans[i + 1]
            end_t = q.seg.start - q.pre + q.ov
            fo = q.ov
        p.end_t = max(end_t, p.start_t + 0.04)
        p.fade_out = fo
    return plans


def _place(out: np.ndarray, y: np.ndarray, start_t: float):
    s = int(round(start_t * SR))
    if s < 0:
        y, s = y[-s:], 0
    e = min(s + len(y), len(out))
    if e > s:
        out[s:e] += y[:e - s]


def _finish(out: np.ndarray) -> np.ndarray:
    peak = float(np.abs(out).max()) if len(out) else 0.0
    if peak > 0.98:
        out *= 0.98 / peak
    return out


def _edge_fade(y: np.ndarray, ms: float = 8.0):
    k = min(int(ms / 1000.0 * SR), len(y) // 2)
    if k > 1:
        y[:k] *= np.linspace(0, 1, k, dtype=np.float32)
        y[-k:] *= np.linspace(1, 0, k, dtype=np.float32)


# ----------------------------------------------- planeamento partilhado (qualquer motor)
def plan_phrase(ph: list[Plan], o: dict, humanize: float, pitch, tempo: float, frames):
    """Planeamento de uma frase (notas ligadas), igual para PSOLA e WORLD.

    frames(p, L) -> (tm, voiced, mod) é o mapa de tempo da nota p em L frames (depende do motor).
    Devolve (t0, n, parts, W, voiced, mod, semi):
      parts  – [(plano, frame_inicial, frame_final, tm, peso)] com o peso de cada nota por frame;
      W      – soma dos pesos por frame (para normalizar);
      voiced – [n] bool, mod – [n] variação natural, semi – [n] curva de pitch em semitonos
               (portamento + vibrato + humanização + curva desenhada)."""
    fp = FRAME_MS / 1000.0
    t0 = ph[0].start_t

    def F(t):
        return int(round((t - t0) / fp))

    starts = [F(p.start_t) for p in ph]
    ends = [max(F(p.end_t), starts[k] + 4) for k, p in enumerate(ph)]
    n = max(ends) + 1
    accw = np.zeros(n)
    accv = np.zeros(n)
    accm = np.zeros(n)
    parts = []
    for k, p in enumerate(ph):
        s, e = starts[k], ends[k]
        L = e - s
        tm, voiced, mod = frames(p, L)
        w = np.ones(L)
        if p.joined_prev:
            fin = max(0, min(L, ends[k - 1] - s))
            if fin > 1:
                w[:fin] = _smooth(fin)
        if p.joined_next:
            fout = max(0, min(L, e - starts[k + 1]))
            if fout > 1:
                w[L - fout:] *= _smooth(fout)[::-1]
        accw[s:e] += w
        accv[s:e] += w * voiced
        accm[s:e] += w * mod
        parts.append((p, s, e, tm, w))
    W = np.maximum(accw, 1e-3)
    voiced = (accv / W) > 0.5
    mod = accm / W

    # curva de pitch em semitons: degrau no meio da consoante de cada nota, depois suavizada
    semi = np.full(n, ph[0].seg.pitch, dtype=np.float64)
    for p in ph[1:]:
        semi[max(F((p.start_t + p.seg.start) / 2), 0):] = p.seg.pitch
    wd = int(round(o["portamento_ms"] / FRAME_MS))
    if wd > 1:
        # duas médias móveis seguidas = transição em «S» (sem cantos no início e no fim do
        # glissando); a largura total continua a ser o portamento pedido
        k = max(wd // 2, 1)
        for _ in range(2):
            padded = np.pad(semi, (k // 2, k - 1 - k // 2), mode="edge")
            semi = np.convolve(padded, np.ones(k) / k, mode="valid")
    depth = o["vibrato_depth"] / 100.0
    if depth > 0:
        delay, rate = o["vibrato_delay_ms"] / 1000.0, o["vibrato_rate"]
        for p in ph:
            if p.seg.kind != "cv":
                continue
            a, b = max(F(p.seg.note_start), 0), min(F(p.seg.note_end), n)
            if b <= a:
                continue
            tt = (np.arange(a, b) - a) * fp
            amp = np.clip((tt - delay) / 0.25, 0.0, 1.0)
            semi[a:b] += depth * amp * np.sin(2 * np.pi * rate * np.maximum(tt - delay, 0))
    semi = semi + humanize_curve(n, humanize, seed=int(round(t0 * 1000)) & 0xFFFF)
    if pitch:   # curva de pitch desenhada pelo utilizador
        semi = semi + pc.sample(pitch, (t0 + np.arange(n) * fp) * tempo / 60.0) / 100.0
    return t0, n, parts, W, voiced, mod, semi


def note_semitones(o: dict, humanize: float, pitch, p: Plan, plans: list[Plan], i: int, L: int,
                   cons: float, tempo: float) -> np.ndarray:
    """Curva de pitch (semitons) de uma nota isolada: portamento a partir da anterior, humanização e
    curva desenhada. cons = duração da consonante da amostra (s)."""
    fp = FRAME_MS / 1000.0
    semi = np.full(L, p.seg.pitch, dtype=np.float64)
    if p.joined_prev and abs(plans[i - 1].seg.pitch - p.seg.pitch) > 1e-6:
        nc = int(round(cons * p.scale / fp))
        g = min(max(int(o["portamento_ms"] / FRAME_MS), 1), L - nc)
        if g > 0:
            semi[nc:nc + g] = np.linspace(plans[i - 1].seg.pitch, p.seg.pitch, g)
    semi = semi + humanize_curve(L, humanize, seed=i)
    if pitch:
        semi = semi + pc.sample(pitch, (p.start_t + np.arange(L) * fp) * tempo / 60.0) / 100.0
    return semi


# ------------------------------------------------------------------ base
class Resampler:
    id = ""
    name = ""
    description = ""
    unavailable_hint = ""   # texto (pt) mostrado na aba Motor quando available() é False

    def __init__(self, opts: dict):
        self.opts = opts

    @classmethod
    def available(cls) -> bool:
        """False se faltar uma dependência opcional (o motor aparece desativado na aba Motor)."""
        return True

    def render(self, segments, synth: Synthesizer, bank, tempo: float, progress=None):
        raise NotImplementedError


# ------------------------------------------------------- base dos motores «por frases»
class PhraseResampler(Resampler):
    """Divide as notas em frases (notas ligadas) e chama `_phrase` para cada uma; o PSOLA e o WORLD
    só diferem em como sintetizam uma frase."""

    def begin(self):
        """Chamado antes de renderizar (os motores com dependências opcionais verificam-nas aqui)."""

    def _phrase(self, ph: list[Plan], synth, o: dict, tempo: float):   # pragma: no cover
        """Devolve (áudio float32, instante inicial em s) da frase."""
        raise NotImplementedError

    def render(self, segments, synth, bank, tempo, progress=None):
        if not segments:
            return np.zeros(SR // 2, dtype=np.float32)
        o = self.opts
        self.begin()
        synth.humanize = float(o["humanize"])
        plans = make_plan(segments, o["join_gap_ms"] / 1000.0)
        phrases, cur = [], []
        for p in plans:
            cur.append(p)
            if not p.joined_next:
                phrases.append(cur)
                cur = []
        out = np.zeros(int((max(p.end_t for p in plans) + 0.5) * SR), dtype=np.float32)
        for k, ph in enumerate(phrases):
            if progress:
                progress(k, len(phrases))
            y, t0 = self._phrase(ph, synth, o, tempo)
            _place(out, y, t0)
        if progress:
            progress(len(phrases), len(phrases))
        return _finish(out)


# -------------------------------------------------------------- PSOLA por frases
class PsolaPhraseResampler(PhraseResampler):
    id = "psola_phrase"
    name = "PSOLA por frases (experimental)"
    description = ("Motor próprio, ainda instável: usa períodos reais da gravação (TD-PSOLA). As "
                   "notas ligadas partilham a mesma curva de pitch e as mesmas marcas, com "
                   "portamento contínuo, crossfade em fase e vogais longas esticadas sem repetir "
                   "sempre o mesmo ciclo. Suporta vibrato e «humanização».")

    def _phrase(self, ph: list[Plan], synth: Synthesizer, o: dict, tempo: float):
        t0, n, parts, W, voiced, mod, semi = plan_phrase(
            ph, o, synth.humanize, getattr(self, "pitch", None), tempo,
            lambda p, L: synth.plan_frames(p.seg.entry, L, p.scale, not p.joined_next))
        f0 = np.where(voiced, midi_to_hz(semi) * mod, 0.0)

        lm = float(o.get("level_match", 0.0))
        srcs = [{"a": synth._analyze(p.seg.entry), "s": s, "tm": tm, "w": w / W[s:e],
                 "g": synth.level_gain(p.seg.entry, lm)}
                for p, s, e, tm, w in parts]
        y = synth.render(srcs, f0, voiced)
        _edge_fade(y)
        return y, t0


# ----------------------------------------------- base nota-a-nota (mistura de áudio)
class PerSegmentResampler(Resampler):
    def render(self, segments, synth, bank, tempo, progress=None):
        if not segments:
            return np.zeros(SR // 2, dtype=np.float32)
        synth.humanize = float(self.opts["humanize"])
        plans = make_plan(segments, self.opts["join_gap_ms"] / 1000.0)
        out = np.zeros(int((max(p.end_t for p in plans) + 0.5) * SR), dtype=np.float32)
        self.begin()
        try:
            for i, p in enumerate(plans):
                if progress:
                    progress(i, len(plans))
                y = self.render_segment(p, plans, i, synth, bank, tempo)
                if y is None or len(y) < 4:
                    continue
                fin = _smooth(min(int(p.fade_in * SR), len(y) // 2))
                fout = _smooth(min(int(p.fade_out * SR), len(y) // 2))
                if len(fin):
                    y[:len(fin)] *= fin
                if len(fout):
                    y[-len(fout):] *= fout[::-1]
                _place(out, y, p.start_t)
        finally:
            self.end()
        if progress:
            progress(len(plans), len(plans))
        return _finish(out)

    def begin(self):
        pass

    def end(self):
        pass

    def render_segment(self, p, plans, i, synth, bank, tempo):  # pragma: no cover
        raise NotImplementedError


class PsolaNoteResampler(PerSegmentResampler):
    id = "psola_note"
    name = "PSOLA nota a nota (experimental)"
    description = ("Sintetiza cada amostra separadamente (TD-PSOLA) e junta com crossfade de "
                   "áudio, como o UTAU. Mais simples e previsível, mas as transições são menos "
                   "suaves do que no modo «por frases».")

    def render_segment(self, p, plans, i, synth, bank, tempo):
        fp = FRAME_MS / 1000.0
        L = max(int(round((p.end_t - p.start_t) / fp)), 4)
        tm, voiced, mod = synth.plan_frames(p.seg.entry, L, p.scale, not p.joined_next)
        semi = note_semitones(self.opts, synth.humanize, getattr(self, "pitch", None), p, plans, i, L,
                              synth._analyze(p.seg.entry).cons, tempo)
        f0 = np.where(voiced, midi_to_hz(semi) * mod, 0.0)
        src = [{"a": synth._analyze(p.seg.entry), "s": 0, "tm": tm, "w": np.ones(L),
                "g": synth.level_gain(p.seg.entry, float(self.opts.get("level_match", 0.0)))}]
        y = synth.render(src, f0, voiced)
        _edge_fade(y, 3.0)
        return y


# ------------------------------------------------------------ resampler externo
def _num(x: float) -> str:
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return s or "0"


def read_audio(path: str) -> np.ndarray:
    try:
        import soundfile as sf
        x, sr = sf.read(path, dtype="float32", always_2d=True)
    except ImportError:
        from scipy.io import wavfile
        sr, x = wavfile.read(path)
        x = x.astype(np.float32)
        if x.dtype.kind != "f" or np.abs(x).max() > 1.5:
            x = x / 32768.0
        x = x.reshape(len(x), -1)
    x = x.mean(axis=1)
    if sr != SR:
        g = gcd(sr, SR)
        x = resample_poly(x, SR // g, sr // g).astype(np.float32)
    return np.ascontiguousarray(x, dtype=np.float32)


def _ascii_tmpdir() -> str:
    """Pasta temporária só com ASCII: o resampler.exe (32 bits, API ANSI) rebenta com outros carateres."""
    cands = [tempfile.gettempdir(), os.environ.get("PUBLIC", ""), os.environ.get("ProgramData", ""),
             (os.environ.get("SystemDrive", "C:") + "\\")]
    for c in cands:
        if c and c.isascii() and os.path.isdir(c):
            try:
                return tempfile.mkdtemp(prefix="chrvoice_", dir=c)
            except OSError:
                continue
    return tempfile.mkdtemp(prefix="chrvoice_")


class ExternalResampler(PerSegmentResampler):
    id = "external"
    name = "Resampler externo (compatível UTAU)"
    description = ("Chama um .exe de resampler no protocolo UTAU para cada nota e junta o resultado "
                   "com crossfade. O programa não inclui nenhum: indique o caminho do seu ou ponha "
                   "um resampler.exe na pasta «resampler». As notas são processadas em paralelo e guardadas em cache: só as notas "
                   "novas ou alteradas voltam a ser renderizadas. A curva de pitch desenhada é enviada como pitch bend; o portamento e "
                   "o vibrato automáticos do programa não se aplicam. Em Linux/macOS usa «wine» para .exe.")

    def begin(self):
        path = (self.opts.get("external_path") or "").strip() or bundled_resampler()
        if not path or not os.path.isfile(path):
            raise RuntimeError(tr("Resampler externo não encontrado. Defina o caminho em Motor de síntese "
                                  "(Ctrl+E) ou ponha o resampler.exe na pasta «resampler»."))
        self.path = path
        self.use_cache = bool(self.opts.get("use_cache", True))
        self.tmp = _ascii_tmpdir()
        self._ascii: dict[str, str] = {}
        self._src: dict[str, str] = {}
        self._src_id: dict[str, str] = {}
        self._exe_id = cache.file_signature(path)
        if self.use_cache:
            cache.ensure_dir()

    def end(self):
        shutil.rmtree(getattr(self, "tmp", ""), ignore_errors=True)

    def _source(self, bank, entry) -> tuple[str, str]:
        """(caminho do wav, identificação para a cache). Corre na thread principal do render."""
        root = getattr(bank.source, "root", None)
        if root:  # pasta aberta: usa o original (mantém caches .frq do resampler)
            fp = os.path.join(root, *entry.wav.split("/"))
            sig = cache.file_signature(fp)
            if not fp.isascii():  # o .exe não abre caminhos com japonês/acentos: usa uma cópia ASCII
                if fp not in self._ascii:
                    dst = os.path.join(self.tmp, f"a{len(self._ascii)}.wav")
                    shutil.copyfile(fp, dst)
                    self._ascii[fp] = dst
                return self._ascii[fp], sig
            return fp, sig
        if entry.wav not in self._src:  # .chrvoice: ficheiro temporário apagado no fim
            data = bank.source.read(entry.wav)
            fp = os.path.join(self.tmp, f"src{len(self._src)}.wav")
            with open(fp, "wb") as f:
                f.write(data)
            self._src[entry.wav] = fp
            self._src_id[entry.wav] = "bytes:" + hashlib.blake2b(data, digest_size=16).hexdigest()
        return self._src[entry.wav], self._src_id[entry.wav]

    def _bend(self, p, tempo) -> str:
        """Pitch bend UTAU (1 ponto por 1/96 de tempo, a partir do início do segmento)."""
        if not getattr(self, "pitch", None):
            return "AA"
        step = 60.0 / tempo / 96.0
        n = min(int((p.end_t - p.start_t) / step) + 2, 12000)
        t = p.start_t + np.arange(n) * step
        c = pc.sample(self.pitch, t * tempo / 60.0)
        if not np.any(np.abs(c) > 0.5):
            return "AA"
        return pc.encode_bend(np.round(c + (p.seg.pitch - round(p.seg.pitch)) * 100.0))

    def _job(self, p, i, bank, tempo) -> dict:
        e = p.seg.entry
        m = int(round(p.seg.pitch))
        src, src_id = self._source(bank, e)
        # Como o UTAU: a consoante (zona fixa) vai sempre com o valor do oto; quando a nota anterior é
        # curta e o preutterance foi encolhido (p.scale < 1), a consoante é acelerada pela velocity
        # (fator de duração 2^(1 - v/100); v=100 normal, 200 = metade do tempo).
        vel = 100 if abs(p.scale - 1.0) < 0.001 else int(round(min(200.0, max(0.0, 100.0 * (1.0 - math.log2(p.scale))))))
        want_ms = max(1, int(round((p.end_t - p.start_t) * 1000)))
        run_ms = max(want_ms, MIN_NOTE_MS)  # notas minúsculas fazem o resampler.exe crashar: pede mais e corta depois
        args = [f"{NOTE_NAMES[m % 12]}{m // 12 - 1}", str(vel), self.opts.get("external_flags", "") or "",
                _num(e.offset), str(run_ms),
                _num(e.consonant), _num(e.cutoff), "100", "0", f"!{tempo:g}", self._bend(p, tempo)]
        key = cache.make_key(self._exe_id, src_id, *args)
        # voicebanks encriptados (.chrvoice) nunca vão para a cache em disco
        cacheable = self.use_cache and bool(getattr(bank.source, "root", None))
        return {"src": src, "args": args, "i": i, "alias": p.seg.alias,
                "trim": int(want_ms / 1000.0 * SR) if run_ms > want_ms else 0,
                "cache": cache.path_for(key) if cacheable else None}

    def _run(self, job: dict) -> np.ndarray:
        final = job["cache"]
        if final and os.path.isfile(final) and os.path.getsize(final) > 100:
            try:
                y = read_audio(final)
                cache.touch(final)
                return y
            except Exception:  # noqa: BLE001  ficheiro de cache estragado: renderiza de novo
                pass
        out = os.path.join(self.tmp, f"o{job['i']}.wav")
        a = job["args"]
        cmd = [self.path, job["src"], out] + a
        if os.name != "nt" and self.path.lower().endswith(".exe"):
            cmd.insert(0, "wine")
        kw = {}
        if os.name == "nt":   # sem janela; em segundo plano com prioridade abaixo do normal (a interface não engasga)
            kw["creationflags"] = 0x08000000 | (0x00004000 if self.opts.get("_low_priority") else 0)
        r = subprocess.run(cmd, capture_output=True, timeout=120,
                           cwd=os.path.dirname(self.path) or None, **kw)
        if not os.path.exists(out):
            raise RuntimeError(tr("O resampler não gerou áudio para «{alias}» (código {code}). {out}",
                                  alias=job["alias"], code=f"{r.returncode & 0xFFFFFFFF:#x}",
                                  out=((r.stderr or r.stdout).decode(errors="replace")[-300:]
                                       + " | " + " ".join([os.path.basename(self.path), job["src"]] + a))))
        y = read_audio(out)
        if final and r.returncode == 0 and len(y) > 4:  # só guarda notas que correram bem
            try:
                part = os.path.join(cache.CACHE_DIR, f"{os.path.basename(final)[:-4]}.{os.getpid()}.{threading.get_ident()}.part")
                shutil.copyfile(out, part)
                os.replace(part, final)   # escrita atómica: nunca fica meio ficheiro na cache
            except OSError:
                pass
        return y

    def render(self, segments, synth, bank, tempo, progress=None):
        if not segments:
            return np.zeros(SR // 2, dtype=np.float32)
        plans = make_plan(segments, self.opts["join_gap_ms"] / 1000.0)
        out = np.zeros(int((max(p.end_t for p in plans) + 0.5) * SR), dtype=np.float32)
        n = len(plans)
        threads = int(self.opts.get("threads", 0) or 0) or min(8, os.cpu_count() or 2)
        self.begin()
        ex = ThreadPoolExecutor(max_workers=max(1, threads))
        try:
            jobs = [self._job(p, i, bank, tempo) for i, p in enumerate(plans)]
            seen: dict[str, object] = {}   # notas iguais na mesma música só passam uma vez pelo resampler
            futures = []
            for j in jobs:
                k = j["cache"]
                if k is None or k not in seen:
                    seen[k or id(j)] = ex.submit(self._run, j)
                futures.append(seen[k or id(j)])
            for i, (p, fu) in enumerate(zip(plans, futures)):
                if progress:
                    progress(i, n)
                y = fu.result().copy()   # em ordem; as seguintes já estão a ser calculadas em paralelo
                if jobs[i]["trim"]:
                    y = y[:jobs[i]["trim"]]
                if y is None or len(y) < 4:
                    continue
                fin = _smooth(min(int(p.fade_in * SR), len(y) // 2))
                fout = _smooth(min(int(p.fade_out * SR), len(y) // 2))
                if len(fin):
                    y[:len(fin)] *= fin
                if len(fout):
                    y[-len(fout):] *= fout[::-1]
                _place(out, y, p.start_t)
        except BaseException:
            ex.shutdown(wait=False, cancel_futures=True)
            raise
        finally:
            ex.shutdown(wait=True)
            self.end()
        if self.use_cache:
            cache.trim()
        if progress:
            progress(n, n)
        return _finish(out)


RESAMPLERS = {c.id: c for c in (ExternalResampler, PsolaPhraseResampler, PsolaNoteResampler)}


def register(*classes):
    """Regista motores extra (o WORLD regista-se a partir de core/world_engine.py)."""
    for c in classes:
        RESAMPLERS[c.id] = c
