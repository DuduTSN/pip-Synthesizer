"""Motor de síntese PSOLA (sem dependências além de numpy/scipy).

Substitui o antigo motor WORLD (pyworld). Funciona assim:

  1. Análise (uma vez por amostra, em cache): deteta o pitch com YIN e coloca «marcas de pitch»
     (um pico por período da voz). Zonas sem voz (consoantes surdas, ruído) recebem marcas a
     intervalos fixos.
  2. Síntese (TD-PSOLA): para cada marca de síntese, ao ritmo do pitch pretendido, recorta-se
     um período (janela de Hann de 2 períodos) da amostra original e soma-se. A forma de onda
     de cada período é a da gravação real, por isso o timbre e os formantes mantêm-se naturais
     (nada de «zumbido» de vocoder).
  3. Vogais longas são esticadas percorrendo o miolo estável da amostra para a frente e para
     trás (em vez de repetir o mesmo período), o que evita o som robótico.
  4. Em notas ligadas, todas as notas da frase partilham as MESMAS marcas de síntese, por isso
     o crossfade entre amostras é feito em fase (sem cancelamentos nem «cliques»).

O módulo expõe Synthesizer (análise + síntese) e as constantes SR / FRAME_MS.
"""
from __future__ import annotations

from math import gcd

import numpy as np
from scipy.signal import butter, resample_poly, sosfiltfilt

SR = 44100
FRAME_MS = 5.0
F0_FLOOR, F0_CEIL = 60.0, 900.0
U_HOP = int(0.006 * SR)          # distância entre marcas em zonas sem voz (6 ms)
PAD = int(0.06 * SR)             # margem de zeros à volta de cada amostra
_YIN_SR = 16000


def midi_to_hz(m):
    return 440.0 * 2.0 ** ((np.asarray(m, dtype=np.float64) - 69.0) / 12.0)


# --------------------------------------------------------------------------- pitch (YIN)
def track_f0(x: np.ndarray, sr: int = SR, hop_ms: float = FRAME_MS,
             fmin: float = F0_FLOOR, fmax: float = F0_CEIL) -> np.ndarray:
    """f0 (Hz) por frame de `hop_ms`; 0 = sem voz. Algoritmo YIN com correção de oitavas."""
    nfr = int(len(x) / sr / (hop_ms / 1000.0)) + 1
    if len(x) < sr * 0.03:
        return np.zeros(nfr)
    g = gcd(sr, _YIN_SR)
    y = resample_poly(x, _YIN_SR // g, sr // g) if sr != _YIN_SR else np.asarray(x, dtype=np.float64)
    tau_min, tau_max = int(_YIN_SR / fmax), int(np.ceil(_YIN_SR / fmin))
    W = 512
    L = W + tau_max + 1
    hop = int(round(_YIN_SR * hop_ms / 1000.0))
    yp = np.pad(y, (W // 2, L + hop))                # a janela de integração fica centrada na frame
    idx = (np.arange(nfr) * hop)[:, None] + np.arange(L)[None, :]
    fr = yp[np.clip(idx, 0, len(yp) - 1)]           # [F, L]
    a = fr[:, :W]
    N = 2048
    r = np.fft.irfft(np.conj(np.fft.rfft(a, N, axis=1)) * np.fft.rfft(fr, N, axis=1), N, axis=1)
    r = r[:, :tau_max + 1]
    e = np.sum(a * a, axis=1)[:, None]
    cs = np.concatenate([np.zeros((len(fr), 1)), np.cumsum(fr * fr, axis=1)], axis=1)
    taus = np.arange(tau_max + 1)
    b = cs[:, W + taus] - cs[:, taus]
    d = e + b - 2.0 * r
    d[:, 0] = 0.0
    cum = np.cumsum(d[:, 1:], axis=1)
    cm = np.ones_like(d)
    cm[:, 1:] = d[:, 1:] * taus[1:] / np.maximum(cum, 1e-12)

    f0 = np.zeros(nfr)
    energy = np.sqrt(np.mean(a * a, axis=1))
    gate = max(float(energy.max()) * 0.02, 1e-4)
    for i in range(nfr):
        if energy[i] < gate:
            continue
        c = cm[i]
        seg = c[tau_min:tau_max]
        below = np.nonzero(seg < 0.18)[0]
        if len(below):
            t = int(below[0]) + tau_min
            while t + 1 < tau_max and c[t + 1] < c[t]:
                t += 1
        else:
            t = int(np.argmin(seg)) + tau_min
            if c[t] > 0.35:
                continue
        if 1 <= t < tau_max:  # interpolação parabólica
            s0, s1, s2 = c[t - 1], c[t], c[t + 1]
            den = s0 - 2 * s1 + s2
            tf = t + (0.5 * (s0 - s2) / den if abs(den) > 1e-12 else 0.0)
        else:
            tf = float(t)
        f0[i] = _YIN_SR / tf
    return _clean_f0(f0)


def _clean_f0(f0: np.ndarray) -> np.ndarray:
    f0 = f0.copy()
    n = len(f0)
    # correção de saltos de oitava em relação à mediana local
    for i in range(n):
        if f0[i] <= 0:
            continue
        nb = f0[max(0, i - 6):i + 7]
        nb = nb[nb > 0]
        if len(nb) < 3:
            continue
        med = float(np.median(nb))
        for _ in range(2):
            if f0[i] > med * 1.7:
                f0[i] /= 2.0
            elif f0[i] < med * 0.6:
                f0[i] *= 2.0
    # remove frames de voz isoladas (< 3 frames)
    v = f0 > 0
    i = 0
    while i < n:
        if v[i]:
            j = i
            while j < n and v[j]:
                j += 1
            if j - i < 3:
                f0[i:j] = 0.0
            i = j
        else:
            i += 1
    # tapa buracos curtos (≤ 4 frames) entre zonas com voz
    v = f0 > 0
    i = 0
    while i < n:
        if not v[i]:
            j = i
            while j < n and not v[j]:
                j += 1
            if j - i <= 4 and i > 0 and j < n:
                f0[i:j] = np.interp(np.arange(i, j), [i - 1, j], [f0[i - 1], f0[j]])
            i = j
        else:
            i += 1
    # alisa ligeiramente (mediana de 3) para tirar saltos de 1 frame
    out = f0.copy()
    for i in range(1, n - 1):
        if f0[i - 1] > 0 and f0[i] > 0 and f0[i + 1] > 0:
            out[i] = float(np.median(f0[i - 1:i + 2]))
    return out


# ----------------------------------------------------------------------- marcas de pitch
def pitch_marks(x: np.ndarray, f0: np.ndarray):
    """Devolve (marks[int amostras], period[int], voiced[bool])."""
    n = len(x)
    hop = SR * FRAME_MS / 1000.0
    sos = butter(2, 1200.0, btype="low", fs=SR, output="sos")
    xs = sosfiltfilt(sos, x) if n > 64 else x

    def f0_at(sample: float) -> float:
        i = min(max(int(sample / hop), 0), len(f0) - 1)
        v = f0[i]
        if v <= 0:  # procura o vizinho com voz mais próximo
            for k in (1, -1, 2, -2, 3, -3):
                if 0 <= i + k < len(f0) and f0[i + k] > 0:
                    return float(f0[i + k])
            return 150.0
        return float(v)

    voiced_frames = f0 > 0
    runs = []
    i = 0
    while i < len(f0):
        if voiced_frames[i]:
            j = i
            while j < len(f0) and voiced_frames[j]:
                j += 1
            runs.append((int(i * hop), min(int(j * hop), n)))
            i = j
        else:
            i += 1

    vm: list[np.ndarray] = []
    for a, b in runs:
        if b - a < SR * 0.012:
            continue
        seg = xs[a:b]
        s = 1.0 if seg.max() >= -seg.min() else -1.0
        y = s * xs
        p0 = a + int(np.argmax(y[a:b]))
        marks = [p0]
        m = p0
        while True:  # para a frente
            T = SR / f0_at(m)
            lo, hi = int(m + 0.72 * T), int(m + 1.28 * T)
            if lo >= b - 1:
                break
            hi = min(hi, b)
            if hi - lo < 2:
                break
            w = y[lo:hi]
            pen = np.abs(np.arange(lo, hi) - (m + T)) / T
            k = lo + int(np.argmax(w - 0.35 * np.abs(w).max() * pen))
            if k <= m:
                break
            marks.append(k)
            m = k
        m = p0
        while True:  # para trás
            T = SR / f0_at(m)
            lo, hi = int(m - 1.28 * T), int(m - 0.72 * T)
            if hi <= a + 1:
                break
            lo = max(lo, a)
            if hi - lo < 2:
                break
            w = y[lo:hi]
            pen = np.abs(np.arange(lo, hi) - (m - T)) / T
            k = lo + int(np.argmax(w - 0.35 * np.abs(w).max() * pen))
            if k >= m:
                break
            marks.insert(0, k)
            m = k
        if len(marks) >= 3:
            vm.append(np.array(marks, dtype=np.int64))

    # zonas sem voz → marcas fixas
    covered = np.zeros(n, dtype=bool)
    for arr in vm:
        covered[arr[0]:arr[-1] + 1] = True
    um = []
    i = 0
    while i < n:
        if covered[i]:
            i += 1
            continue
        j = i
        while j < n and not covered[j]:
            j += 1
        if j - i >= U_HOP // 2:
            um.append(np.arange(i + U_HOP // 2, j, U_HOP, dtype=np.int64))
        i = j

    items = [(arr, True) for arr in vm] + [(arr, False) for arr in um if len(arr)]
    if not items:
        arr = np.arange(U_HOP, max(n, U_HOP * 2), U_HOP, dtype=np.int64)
        items = [(arr, False)]
    items.sort(key=lambda it: it[0][0])
    marks, per, voiced = [], [], []
    lo_p, hi_p = SR / F0_CEIL * 0.9, SR / F0_FLOOR * 1.1
    for arr, v in items:
        if v:
            gaps = np.diff(arr).astype(np.float64)
            p = np.empty(len(arr))
            p[1:-1] = (gaps[:-1] + gaps[1:]) / 2.0
            p[0], p[-1] = gaps[0], gaps[-1]
            p = np.clip(p, lo_p, hi_p)
        else:
            p = np.full(len(arr), float(U_HOP))
        marks.append(arr)
        per.append(np.round(p).astype(np.int64))
        voiced.append(np.full(len(arr), v))
    return np.concatenate(marks), np.concatenate(per), np.concatenate(voiced)


# ------------------------------------------------------------------------------- análise
class _Analysis:
    __slots__ = ("xp", "marks", "mark_t", "per", "voiced", "f0", "cons", "dur", "ref_f0",
                 "voiced_frac", "tracker", "rms")


def humanize_curve(n: int, amount: float, seed: int = 0) -> np.ndarray:
    """Variação lenta de pitch (em semitons) que imita a instabilidade natural da voz."""
    if amount <= 0 or n < 4:
        return np.zeros(n)
    rng = np.random.default_rng(seed)

    def smooth(width: int) -> np.ndarray:
        z = rng.standard_normal(n + 2 * width)
        k = np.hanning(width * 2 + 1)
        z = np.convolve(z, k / k.sum(), mode="same")[width:width + n]
        s = z.std()
        return z / s if s > 0 else z

    return amount * (0.035 * smooth(5) + 0.05 * smooth(40))


def time_map(dur: float, cons: float, f0: np.ndarray, ref_f0: float, L: int,
             cons_scale: float = 1.0, keep_tail: bool = True):
    """Mapa de tempo de uma nota. Para L frames de 5 ms devolve (tm[L], voiced[L], mod[L]):

    tm     – instante (s) da amostra original usado em cada frame de saída;
    voiced – há voz nessa zona da amostra;
    mod    – variação natural de pitch da amostra (multiplicador do pitch-alvo).

    A consonante mantém a velocidade (escalada por cons_scale); o início da vogal e o fim
    (se keep_tail) passam a 1x e só o miolo estável é esticado, percorrido para a frente e
    para trás (não repete o mesmo período mil vezes).

    dur/cons: duração da amostra e da consonante (s); f0: pitch da amostra por frame de 5 ms
    (0 = sem voz); ref_f0: pitch típico da vogal. É independente do motor (PSOLA ou WORLD)."""
    fp = FRAME_MS / 1000.0
    L = max(int(L), 2)
    c = cons
    nc = min(int(round(c * cons_scale / fp)), L) if c > 0 else 0
    tm = np.empty(L)
    if nc > 0:
        tm[:nc] = np.linspace(0.0, c, nc, endpoint=False)
    rest = L - nc
    vlen = max(dur - c, fp)
    if rest > 0:
        out_t = np.arange(rest) * fp
        if out_t[-1] + fp <= vlen + 1e-9:
            tm[nc:] = c + out_t
        elif vlen < 0.03:
            tm[nc:] = c + np.linspace(0, max(vlen - fp, 0), rest)
        else:
            head = min(vlen * 0.35, 0.12)
            tail = min(vlen * 0.25, 0.12) if keep_tail else 0.0
            M = max(vlen - head - tail, fp)           # miolo disponível
            D = max(rest * fp - head - tail, fp)      # duração do miolo na saída
            n_half = max(1, int(round(D / M)))
            if n_half % 2 == 0:
                n_half += 1                           # acaba no fim do miolo (contínuo)
            speed = n_half * M / D
            pos = np.empty(rest)
            for i, t in enumerate(out_t):
                if t < head:
                    pos[i] = t
                elif t < head + D:
                    u = ((t - head) * speed) % (2 * M)
                    pos[i] = head + (u if u < M else 2 * M - u)
                else:
                    pos[i] = head + M + (t - head - D)
            tm[nc:] = c + np.minimum(pos, vlen - fp)
    tm = np.clip(tm, 0.0, dur)

    fi = np.clip(np.round(tm / fp).astype(int), 0, len(f0) - 1)
    f_src = f0[fi]
    voiced = f_src > 0
    mod = np.ones(L)
    if ref_f0 > 0:
        ratio = np.where(voiced, f_src / ref_f0, 1.0)
        expo = np.where(np.arange(L) < nc, 1.0, 0.25)
        mod = np.clip(ratio ** expo, 0.6, 1.7)
    return tm, voiced, mod


class Synthesizer:
    def __init__(self, bank):
        self.bank = bank
        self.humanize = 0.5  # 0 = perfeitamente estável, 1 = bastante «viva»
        self._cache: dict[tuple, _Analysis] = {}
        self._win: dict[int, np.ndarray] = {}
        self._ref: float | None = None   # volume típico (RMS das vogais) das amostras do banco

    # ------------------------------------------------------------- análise
    def _segment(self, entry) -> np.ndarray:
        """Zona útil da amostra (offset/cutoff do oto), sem DC e com pequenos fades nas pontas."""
        x, sr = self.bank.read_wav(entry)
        if sr != SR:
            g = gcd(sr, SR)
            x = resample_poly(x, SR // g, sr // g)
        off = min(max(int(entry.offset * SR / 1000), 0), max(len(x) - 1, 0))
        # convenção UTAU: cutoff > 0 = distância (ms) ao FIM do ficheiro; cutoff < 0 = comprimento
        # (ms) da zona útil a partir do offset; 0 = até ao fim
        if entry.cutoff > 0:
            end = len(x) - int(entry.cutoff * SR / 1000)
        elif entry.cutoff < 0:
            end = off + int(-entry.cutoff * SR / 1000)
        else:
            end = len(x)
        end = min(max(end, off + int(0.05 * SR)), len(x))
        seg = np.ascontiguousarray(x[off:end], dtype=np.float64)
        if len(seg) < int(0.05 * SR):
            seg = np.pad(seg, (0, int(0.05 * SR) - len(seg)))
        seg = seg - float(np.mean(seg))  # tira offset DC
        # pequeno fade nas pontas (evita cliques ao recortar)
        k = min(int(0.003 * SR), len(seg) // 4)
        if k > 1:
            seg[:k] *= np.linspace(0, 1, k)
            seg[-k:] *= np.linspace(1, 0, k)

        return seg

    def _analyze(self, entry) -> _Analysis:
        key = (entry.wav, entry.offset, entry.cutoff, entry.consonant)
        if key in self._cache:
            return self._cache[key]
        seg = self._segment(entry)
        f0 = track_f0(seg)
        marks, per, voiced = pitch_marks(seg, f0)

        a = _Analysis()
        a.xp = np.pad(seg, (PAD, PAD)).astype(np.float32)
        a.marks = marks
        a.mark_t = marks / SR
        a.per = per
        a.voiced = voiced
        a.f0 = f0
        a.dur = len(seg) / SR
        a.cons = min(max(entry.consonant / 1000.0, 0.0), max(a.dur - 0.02, 0.0))
        c = int(a.cons / (FRAME_MS / 1000.0))
        vow = f0[min(c, len(f0) - 1):] if len(f0) else f0
        a.voiced_frac = float((vow > 0).mean()) if len(vow) else 0.0
        vv = vow[vow > 0]
        if len(vv) == 0:
            vv = f0[f0 > 0]
        a.ref_f0 = float(np.median(vv)) if len(vv) else 0.0
        a.tracker = "yin"
        a.rms = self._vowel_rms(seg, a.cons)
        self._cache[key] = a
        return a

    # ------------------------------------------------------------ volume
    @staticmethod
    def _vowel_rms(seg: np.ndarray, cons: float) -> float:
        v = seg[int(cons * SR):]
        if len(v) < int(0.03 * SR):
            v = seg
        return float(np.sqrt(np.mean(v * v))) if len(v) else 0.0

    def level_ref(self) -> float:
        """Volume típico do banco: mediana do RMS das vogais de até 48 amostras espalhadas pelo banco."""
        if self._ref is None:
            ents = list(self.bank.entries.values())
            vals = []
            for e in ents[::max(1, len(ents) // 48)][:48]:
                try:
                    r = self._vowel_rms(self._segment(e), min(max(e.consonant / 1000.0, 0.0), 1.0))
                except Exception:  # noqa: BLE001  (amostra ilegível: ignora)
                    continue
                if r > 1e-5:
                    vals.append(r)
            self._ref = float(np.median(vals)) if vals else 0.0
        return self._ref

    def level_gain(self, entry, amount: float) -> float:
        """Ganho que aproxima o volume desta amostra do volume típico do banco (amount 0..1).

        Evita «saltos» de volume entre notas ligadas quando as amostras foram gravadas com níveis
        diferentes. Limitado a -4,4 dB / +4,6 dB para não estragar a dinâmica da gravação."""
        if amount <= 0:
            return 1.0
        ref, rms = self.level_ref(), self._analyze(entry).rms
        if ref <= 0 or rms <= 1e-6:
            return 1.0
        return float(np.clip((ref / rms) ** amount, 0.6, 1.7))

    # ------------------------------------------------------------ mapa de tempo
    def plan_frames(self, entry, L: int, cons_scale: float = 1.0, keep_tail: bool = True):
        """Para L frames de 5 ms da nota devolve (tm[L], voiced[L], mod[L]). Ver `time_map`."""
        a = self._analyze(entry)
        return time_map(a.dur, a.cons, a.f0, a.ref_f0, L, cons_scale, keep_tail)

    # ------------------------------------------------------------- síntese
    def _hann(self, P: int) -> np.ndarray:
        w = self._win.get(P)
        if w is None:
            w = np.hanning(2 * P + 3)[1:-1].astype(np.float32)  # 2P+1 amostras, sem zeros nas pontas
            self._win[P] = w
        return w

    def render(self, srcs: list[dict], f0: np.ndarray, voiced: np.ndarray) -> np.ndarray:
        """Sintetiza uma frase.

        srcs: lista de {"a": análise, "s": frame inicial, "tm": [L], "w": [L] pesos (soma 1)}
        f0  : [n] pitch-alvo em Hz por frame; voiced: [n] bool.
        Todas as fontes são sobrepostas nas mesmas marcas de síntese (crossfade em fase)."""
        fp = FRAME_MS / 1000.0
        n = len(f0)
        dur = n * fp
        out = np.zeros(int(dur * SR) + 2 * PAD, dtype=np.float32)
        lo_s, hi_s = SR / 1400.0, SR / F0_FLOOR  # síntese até ~1400 Hz (soprano alto)
        bounds = [(s["s"], s["s"] + len(s["tm"])) for s in srcs]
        t = 0.0
        while t < dur:
            x = t / fp
            fi = min(int(x), n - 1)
            if voiced[fi] and f0[fi] > 0:
                S = min(max(SR / f0[fi], lo_s), hi_s)
            else:
                S = float(U_HOP)
            pos = int(round(t * SR))
            for si, s in enumerate(srcs):
                b0, b1 = bounds[si]
                if fi < b0 or fi >= b1:
                    continue
                j = fi - b0
                w = s["w"][j]
                if w < 1e-3:
                    continue
                tmj = s["tm"]
                tau = tmj[j] + ((x - fi) * (tmj[j + 1] - tmj[j]) if j + 1 < len(tmj) else 0.0)
                a = s["a"]
                k = int(np.searchsorted(a.mark_t, tau))
                if k >= len(a.mark_t):
                    k = len(a.mark_t) - 1
                elif k > 0 and tau - a.mark_t[k - 1] < a.mark_t[k] - tau:
                    k -= 1
                P = int(a.per[k])
                m = int(a.marks[k]) + PAD
                seg = a.xp[m - P:m + P + 1]
                if len(seg) != 2 * P + 1:
                    continue
                g = min(max(S / P, 0.5), 2.0) * w * s.get("g", 1.0)
                o0 = pos - P + PAD // 2
                if o0 < 0 or o0 + 2 * P + 1 > len(out):
                    continue
                out[o0:o0 + 2 * P + 1] += (g * self._hann(P)) * seg
            t += S / SR
        return out[PAD // 2:PAD // 2 + int(dur * SR) + PAD]
