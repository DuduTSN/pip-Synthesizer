"""Motor WORLD (pyworld), separado do PSOLA.

O WORLD é um vocoder: analisa cada amostra do voicebank em três partes (pitch, envelope espectral e
aperiodicidade) e volta a sintetizar a voz a partir delas. Como o envelope espectral (os formantes) é
guardado à parte do pitch, dá para pôr a voz em qualquer nota sem mexer no timbre, esticar vogais sem
repetir períodos, deslocar formantes e mexer na respiração. O preço é um som mais «de vocoder» do que
o PSOLA, que reutiliza as ondas reais da gravação.

Este módulo não depende do PSOLA: só reutiliza o que é comum a todos os motores:
  - leitura da zona útil da amostra (offset/cutoff do oto): `Synthesizer._segment`;
  - mapa de tempo da nota (`time_map`), planeamento de frases e curva de pitch (`plan_phrase`,
    `note_semitones`, em core/resamplers.py).

Dois motores, registados em RESAMPLERS:
  * world_phrase – por frases: as notas ligadas partilham a mesma curva de pitch e o espectro passa de
                   uma nota para a outra por interpolação (sem crossfade de áudio);
  * world_note   – nota a nota, com crossfade de áudio (como o UTAU).

O `pyworld` é opcional: sem ele os motores aparecem desativados na aba Motor.
"""
from __future__ import annotations

import threading

import numpy as np

from core.i18n import tr
from core.resamplers import (PerSegmentResampler, PhraseResampler, _edge_fade, note_semitones, plan_phrase,
                             register)
from core.synth import F0_CEIL, FRAME_MS, SR, _clean_f0, midi_to_hz, time_map, track_f0

try:
    import pyworld as pw
except Exception:  # noqa: BLE001  (ImportError, ou DLL em falta no Windows)
    pw = None

F0_FLOOR_W = 71.0          # mínimo do WORLD (o valor por omissão do pyworld: dá o mesmo tamanho de FFT em tudo)
OUT_F0_MIN, OUT_F0_MAX = 50.0, 1400.0
F0_ALGOS = ("yin", "dio", "harvest")
LOG_FLOOR = 1e-14


def available() -> bool:
    return pw is not None


class WorldAnalysis:
    """Análise WORLD de uma amostra (por frames de 5 ms)."""
    __slots__ = ("lsp", "ap", "f0", "nf", "dur", "cons", "ref_f0", "rms")


class WorldBank:
    """Análises WORLD das amostras de um voicebank, em cache (cada amostra só é analisada uma vez).

    Guarda-se o log do envelope espectral (float32): interpolar em log é o que soa bem e poupa memória."""

    def __init__(self, synth):
        self.synth = synth          # só para ler a zona útil da amostra e o volume de referência do banco
        self._cache: dict[tuple, WorldAnalysis] = {}
        self._lock = threading.Lock()

    def analyze(self, entry, algo: str = "yin") -> WorldAnalysis:
        if algo not in F0_ALGOS:
            algo = "yin"
        key = (entry.wav, entry.offset, entry.cutoff, entry.consonant, algo)
        a = self._cache.get(key)
        if a is None:
            with self._lock:        # nunca analisar a mesma amostra duas vezes ao mesmo tempo
                a = self._cache.get(key)
                if a is None:
                    a = self._compute(entry, algo)
                    self._cache[key] = a
        return a

    def _compute(self, entry, algo: str) -> WorldAnalysis:
        seg = np.ascontiguousarray(self.synth._segment(entry), dtype=np.float64)
        if algo == "harvest":
            f0, t = pw.harvest(seg, SR, f0_floor=F0_FLOOR_W, f0_ceil=F0_CEIL, frame_period=FRAME_MS)
        elif algo == "dio":
            f0, t = pw.dio(seg, SR, f0_floor=F0_FLOOR_W, f0_ceil=F0_CEIL, frame_period=FRAME_MS)
            f0 = pw.stonemask(seg, f0, t, SR)
        else:   # «yin»: o pitch do próprio programa (com correção de oitavas), refinado pelo StoneMask
            f0 = np.asarray(track_f0(seg), dtype=np.float64)
            t = np.arange(len(f0)) * (FRAME_MS / 1000.0)
            ref = np.asarray(pw.stonemask(seg, f0, t, SR), dtype=np.float64)
            f0 = np.where((f0 > 0) & (ref > 0), ref, f0)
        f0 = _clean_f0(np.asarray(f0, dtype=np.float64))
        f0 = np.where(f0 >= F0_FLOOR_W, f0, 0.0)
        t = np.arange(len(f0)) * (FRAME_MS / 1000.0)
        sp = pw.cheaptrick(seg, f0, t, SR)
        # O D4C decide voz/ruído com «kThreshold = 0.85»: se a energia acima de
        # 4 kHz passa de 15% do total (100-7900 Hz), o frame é tratado como surdo
        # e a aperiodicidade fica 1.0 por omissão (código-fonte do WORLD, d4c.cpp).
        # Em bancos com sibilo/piso de ruído (gravações silenciosas), vogais
        # perfeitamente periódicas ultrapassavam esse limiar e o WORLD sintetizava-as
        # como ruído — era o «ruído» ouvido com o 01 - E4 e bancos parecidos (o PSOLA
        # não é afetado: toca a amostra tal e qual). 0.3 mantém a salvaguarda para
        # ruído puro (fricativas com rácio ≤ 0.3) sem falsos surdos nas vogais.
        try:
            ap = pw.d4c(seg, f0, t, SR, threshold=0.3)
        except TypeError:      # pyworld antigo sem o parâmetro
            ap = pw.d4c(seg, f0, t, SR)

        a = WorldAnalysis()
        a.lsp = np.log(np.maximum(sp, LOG_FLOOR)).astype(np.float32)
        a.ap = np.asarray(ap, dtype=np.float32)
        a.f0 = f0
        a.nf = len(f0)
        a.dur = len(seg) / SR
        a.cons = min(max(entry.consonant / 1000.0, 0.0), max(a.dur - 0.02, 0.0))
        c = int(a.cons / (FRAME_MS / 1000.0))
        vow = f0[min(c, len(f0) - 1):] if len(f0) else f0
        vv = vow[vow > 0]
        if len(vv) == 0:
            vv = f0[f0 > 0]
        a.ref_f0 = float(np.median(vv)) if len(vv) else 0.0
        a.rms = self.synth._vowel_rms(seg, a.cons)
        return a

    def level_gain(self, a: WorldAnalysis, amount: float) -> float:
        """Ganho que aproxima o volume da amostra do volume típico do banco (amount 0..1); mesmos limites do PSOLA."""
        if amount <= 0:
            return 1.0
        ref = self.synth.level_ref()
        if ref <= 0 or a.rms <= 1e-6:
            return 1.0
        return float(np.clip((ref / a.rms) ** amount, 0.6, 1.7))

    # ------------------------------------------------------------- síntese
    def synthesize(self, srcs: list[dict], f0: np.ndarray, voiced: np.ndarray, o: dict) -> np.ndarray:
        """Sintetiza uma frase.

        srcs : lista de {"a": análise, "s": frame inicial, "tm": [L] instantes da amostra, "w": [L] pesos
               (somam 1 em cada frame), "g": ganho};
        f0   : [n] pitch-alvo em Hz por frame; voiced: [n] bool.
        O espectro e a aperiodicidade de cada frame são a média, pesada, das amostras ativas nele."""
        fp = FRAME_MS / 1000.0
        n = len(f0)
        B = srcs[0]["a"].lsp.shape[1]
        lsp = np.zeros((n, B), dtype=np.float32)
        ap = np.zeros((n, B), dtype=np.float32)
        cov = np.zeros(n, dtype=np.float32)      # peso de fonte em cada frame (0 = nenhuma)
        for s in srcs:
            a, tm = s["a"], s["tm"]
            L = len(tm)
            x = np.clip(np.asarray(tm) / fp, 0.0, a.nf - 1.0)
            i0 = np.floor(x).astype(np.int64)
            i1 = np.minimum(i0 + 1, a.nf - 1)
            fr = (x - i0).astype(np.float32)[:, None]
            w = np.asarray(s["w"], dtype=np.float32)[:, None]
            gain = 2.0 * float(np.log(max(s.get("g", 1.0), 1e-6)))     # o espectro é de potência: amplitude²
            b0 = s["s"]
            lsp[b0:b0 + L] += w * (a.lsp[i0] * (1.0 - fr) + a.lsp[i1] * fr + np.float32(gain))
            ap[b0:b0 + L] += w * (a.ap[i0] * (1.0 - fr) + a.ap[i1] * fr)
            cov[b0:b0 + L] += w[:, 0]

        # Frames sem nenhuma fonte (a última da frase fica uma frame além do fim da última nota)
        # são silêncio, como no PSOLA: sem fonte não há o que tocar. Aqui lsp=0 significaria
        # exp(0)=1, isto é, espectro plano a nível cheio, e o pyworld sintetizava uma explosão
        # de ruído no fim da frase — o «clique» ao acabar uma sequência de notas ligadas.
        empty = cov <= 0.0
        if empty.any():
            lsp[empty] = float(np.log(LOG_FLOOR))
            ap[empty] = 1.0

        shift = float(o.get("world_formant", 0.0))
        if abs(shift) > 1e-6:       # desloca os formantes: S'(f) = S(f / r), sem mexer no pitch
            r = 2.0 ** (shift / 12.0)
            pos = np.clip(np.arange(B) / r, 0.0, B - 1.0)
            j0 = np.floor(pos).astype(np.int64)
            j1 = np.minimum(j0 + 1, B - 1)
            fb = (pos - j0).astype(np.float32)[None, :]
            lsp = lsp[:, j0] * (1.0 - fb) + lsp[:, j1] * fb

        breath = float(o.get("world_breath", 100)) / 100.0
        if abs(breath - 1.0) > 1e-6 and voiced.any():     # só nas frames com voz: as consoantes surdas não mudam
            ap[voiced] = np.clip(ap[voiced] * breath, 0.0, 0.999999)

        f0_out = np.where(voiced & (f0 > 0), np.clip(f0, OUT_F0_MIN, OUT_F0_MAX), 0.0)
        y = pw.synthesize(np.ascontiguousarray(f0_out, dtype=np.float64),
                          np.ascontiguousarray(np.exp(lsp.astype(np.float64))),
                          np.ascontiguousarray(ap.astype(np.float64)), SR, FRAME_MS)
        return np.asarray(y, dtype=np.float32)


def _bank_for(synth) -> WorldBank:
    """O WorldBank vive no Synthesizer do voicebank (que se mantém entre renders): a cache de análises
    sobrevive e só a primeira renderização de cada amostra paga a análise."""
    wb = getattr(synth, "_world_bank", None)
    if wb is None:
        wb = WorldBank(synth)
        synth._world_bank = wb
    return wb


def _require():
    if pw is None:
        raise RuntimeError(tr("O pyworld não está instalado, por isso o motor WORLD não funciona. "
                              "Feche o programa e abra-o pelo iniciar.bat (instala-o sozinho) ou use o PSOLA."))


_UNAVAILABLE = ("O pyworld não está instalado. Abra o programa pelo iniciar.bat para o instalar "
                "(ou: python -m pip install pyworld).")


class WorldPhraseResampler(PhraseResampler):
    id = "world_phrase"
    name = "WORLD por frases (pyworld)"
    description = ("Vocoder WORLD: analisa cada amostra (pitch, espectro e aperiodicidade) e volta a "
                   "sintetizá-la com o pitch pedido, por isso o timbre mantém-se mesmo em saltos grandes. "
                   "As notas ligadas partilham a mesma curva de pitch e o espectro passa de uma para a "
                   "outra por interpolação, sem crossfade de áudio. Suporta vibrato, «humanização», "
                   "formantes e respiração. Pode soar mais «de vocoder» do que o PSOLA.")
    unavailable_hint = _UNAVAILABLE

    @classmethod
    def available(cls) -> bool:
        return available()

    def begin(self):
        _require()

    def _phrase(self, ph, synth, o, tempo):
        wb = _bank_for(synth)
        algo = o.get("world_f0", "yin")
        t0, n, parts, W, voiced, mod, semi = plan_phrase(
            ph, o, float(o["humanize"]), getattr(self, "pitch", None), tempo,
            lambda p, L: self._frames(wb, algo, p, L))
        f0 = np.where(voiced, midi_to_hz(semi) * mod, 0.0)
        lm = float(o.get("level_match", 0.0))
        srcs = []
        for p, s, e, tm, w in parts:
            a = wb.analyze(p.seg.entry, algo)
            srcs.append({"a": a, "s": s, "tm": tm, "w": w / W[s:e], "g": wb.level_gain(a, lm)})
        y = wb.synthesize(srcs, f0, voiced, o)
        _edge_fade(y)
        return y, t0

    @staticmethod
    def _frames(wb: WorldBank, algo: str, p, L: int):
        a = wb.analyze(p.seg.entry, algo)
        return time_map(a.dur, a.cons, a.f0, a.ref_f0, L, p.scale, not p.joined_next)


class WorldNoteResampler(PerSegmentResampler):
    id = "world_note"
    name = "WORLD nota a nota (pyworld)"
    description = ("Vocoder WORLD aplicado a cada amostra separadamente, com crossfade de áudio entre "
                   "notas, como o UTAU. Mais simples e previsível do que o modo «por frases», mas as "
                   "transições são menos suaves. Suporta formantes e respiração.")
    unavailable_hint = _UNAVAILABLE

    @classmethod
    def available(cls) -> bool:
        return available()

    def begin(self):
        _require()

    def render_segment(self, p, plans, i, synth, bank, tempo):
        o = self.opts
        wb = _bank_for(synth)
        a = wb.analyze(p.seg.entry, o.get("world_f0", "yin"))
        fp = FRAME_MS / 1000.0
        L = max(int(round((p.end_t - p.start_t) / fp)), 4)
        tm, voiced, mod = time_map(a.dur, a.cons, a.f0, a.ref_f0, L, p.scale, not p.joined_next)
        semi = note_semitones(o, float(o["humanize"]), getattr(self, "pitch", None), p, plans, i, L, a.cons, tempo)
        f0 = np.where(voiced, midi_to_hz(semi) * mod, 0.0)
        src = [{"a": a, "s": 0, "tm": tm, "w": np.ones(L), "g": wb.level_gain(a, float(o.get("level_match", 0.0)))}]
        y = wb.synthesize(src, f0, voiced, o)
        _edge_fade(y, 3.0)
        return y


register(WorldPhraseResampler, WorldNoteResampler)
