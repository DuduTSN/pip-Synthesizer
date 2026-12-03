"""Vocoder + análise de parâmetros.

Parametrização (igual à do voicebank de exemplo):  MGC = mel-cepstrum (alpha 0.55, gamma 0, c0 = ln ganho),
BAP = PERIODICIDADE (1 = periódico, 0 = ruído; = 1 - aperiodicidade; inferido dos PDFs do voicebank
de exemplo: ~1 nas bandas graves de vogais, ~0 acima de ~5 kHz) em NBAP bandas espaçadas em mel, LF0 = ln Hz.

* `synthesize`  : excitação pulso/ruído misturada por banda + resposta de fase mínima (numpy puro).
* `analyze`     : usa `pyworld` se existir (qualidade); senão um analisador numpy simples (YIN + envelope
                  cepstral) – suficiente para testes, não para produção.
O vocoder original do CS é proprietário; o vocoder aqui NÃO reproduz o som dele, só serve de
pré-escuta/ciclo de treino próprio.
"""
from __future__ import annotations
import numpy as np
from scipy.signal import resample_poly

try:  # opcional
    import pyworld as pw
except Exception:  # pragma: no cover
    pw = None


# ------------------------------------------------------------------ mel-cepstrum
def _beta(omega, alpha):
    return omega + 2.0 * np.arctan2(alpha * np.sin(omega), 1.0 - alpha * np.cos(omega))


def mgc_basis(n_coef: int, alpha: float, nfft: int) -> np.ndarray:
    k = np.arange(nfft // 2 + 1)
    om = np.pi * k / (nfft // 2)
    b = _beta(om, alpha)
    return np.cos(np.outer(b, np.arange(n_coef)))        # (bins, n_coef)


def mgc_to_logmag(mgc: np.ndarray, alpha: float, nfft: int) -> np.ndarray:
    return mgc @ mgc_basis(mgc.shape[1], alpha, nfft).T      # (T, bins)  ln|H|


def logmag_to_mgc(logmag: np.ndarray, n_coef: int, alpha: float, ridge: float = 1e-3) -> np.ndarray:
    nfft = (logmag.shape[1] - 1) * 2
    B = mgc_basis(n_coef, alpha, nfft)
    A = B.T @ B + ridge * np.eye(n_coef)
    return np.linalg.solve(A, B.T @ logmag.T).T


def mel(f):
    return 2595.0 * np.log10(1 + f / 700.0)


def band_to_bins(bap: np.ndarray, fs: int, nfft: int) -> np.ndarray:
    """(T, nb) -> (T, bins): interpola linearmente na escala mel."""
    nb = bap.shape[1]
    f = np.linspace(0, fs / 2, nfft // 2 + 1)
    pos = mel(f) / mel(fs / 2) * (nb - 1)
    lo = np.clip(np.floor(pos).astype(int), 0, nb - 1)
    hi = np.clip(lo + 1, 0, nb - 1)
    w = pos - lo
    return bap[:, lo] * (1 - w) + bap[:, hi] * w


def bins_to_band(ap_bins: np.ndarray, fs: int, nb: int) -> np.ndarray:
    nfft = (ap_bins.shape[1] - 1) * 2
    f = np.linspace(0, fs / 2, nfft // 2 + 1)
    pos = np.clip(np.round(mel(f) / mel(fs / 2) * (nb - 1)).astype(int), 0, nb - 1)
    out = np.zeros((ap_bins.shape[0], nb))
    for b in range(nb):
        m = pos == b
        out[:, b] = ap_bins[:, m].mean(1) if m.any() else 0
    return out


# ------------------------------------------------------------------ síntese
def _min_phase_ir(logmag: np.ndarray, n: int) -> np.ndarray:
    cep = np.fft.irfft(logmag, n)
    fold = np.zeros(n)
    fold[0] = cep[0]
    fold[1:n // 2] = 2 * cep[1:n // 2]
    fold[n // 2] = cep[n // 2]
    return np.fft.irfft(np.exp(np.fft.rfft(fold)), n)


def synthesize(f0: np.ndarray, mgc: np.ndarray, bap: np.ndarray, fs: int, frame_period: int,
               alpha: float = 0.55, nfft: int = 2048, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    T = len(f0)
    n_samp = T * frame_period + nfft
    out = np.zeros(n_samp)
    logmag = mgc_to_logmag(mgc, alpha, nfft)                    # (T, bins) ln|H|
    ap = 1.0 - np.clip(band_to_bins(bap, fs, nfft), 0.0, 1.0) if bap is not None else np.zeros_like(logmag)
    # --- parte periódica: marcas de pitch
    t = 0.0
    while True:
        fi = int(t // frame_period)
        if fi >= T:
            break
        if f0[fi] > 0:
            period = fs / f0[fi]
            fr = min(fi, T - 1)
            amp = np.sqrt(np.clip(1 - ap[fr] ** 2, 0, 1))        # fração periódica por bin
            lm = logmag[fr] + np.log(np.maximum(amp, 1e-4))
            h = _min_phase_ir(lm, nfft) * np.sqrt(period)
            s = int(round(t))
            seg = h[: min(nfft, n_samp - s)]
            out[s:s + len(seg)] += seg
            t += period
        else:
            t += frame_period
    # --- parte aperiódica: ruído filtrado por quadro (OLA)
    win_len = 2 * frame_period
    win = np.hanning(win_len + 1)[:-1] ** 0.5
    for fr in range(T):
        a = ap[fr]
        if not np.any(a > 1e-3):
            continue
        noise = rng.standard_normal(win_len) * win
        spec = np.fft.rfft(noise, nfft)
        spec *= np.exp(logmag[fr]) * a
        seg = np.fft.irfft(spec, nfft)[:win_len] * win
        s = fr * frame_period - frame_period // 2
        lo, hi = max(s, 0), min(s + win_len, n_samp)
        if hi > lo:
            out[lo:hi] += seg[lo - s: hi - s]
    return out[: T * frame_period]


# ------------------------------------------------------------------ análise
def yin_f0(x: np.ndarray, fs: int, frame_period: int, fmin=70.0, fmax=1000.0, thr=0.15) -> np.ndarray:
    ds = max(1, fs // 16000)
    y = resample_poly(x, 1, ds) if ds > 1 else x
    fs2 = fs / ds
    hop = frame_period / ds
    n_fr = int(len(x) // frame_period) + 1
    tmax = int(fs2 / fmin)
    tmin = int(fs2 / fmax)
    W = tmax * 2
    f0 = np.zeros(n_fr)
    for i in range(n_fr):
        c = int(i * hop)
        a = max(c - W // 2, 0)
        seg = y[a: a + W + tmax]
        if len(seg) < W + tmax:
            seg = np.pad(seg, (0, W + tmax - len(seg)))
        if np.abs(seg).max() < 1e-4:
            continue
        n = len(seg)
        ac = np.fft.irfft(np.conj(np.fft.rfft(seg[:W], 2 * n)) * np.fft.rfft(seg, 2 * n))[:tmax + 1]
        cs = np.concatenate([[0], np.cumsum(seg ** 2)])
        e0 = cs[W]
        e_tau = cs[W:W + tmax + 1] - cs[:tmax + 1]
        d = e0 + e_tau - 2 * ac
        d[0] = 0
        cm = np.ones_like(d)
        run = np.cumsum(d[1:])
        cm[1:] = d[1:] * np.arange(1, tmax + 1) / np.maximum(run, 1e-12)
        tau = None
        for k in range(tmin, tmax):
            if cm[k] < thr:
                while k + 1 < tmax and cm[k + 1] < cm[k]:
                    k += 1
                tau = k
                break
        if tau is None:
            continue
        if 0 < tau < tmax:
            a_, b_, c_ = cm[tau - 1], cm[tau], cm[tau + 1]
            den = a_ - 2 * b_ + c_
            tau = tau + (0.5 * (a_ - c_) / den if abs(den) > 1e-12 else 0)
        f0[i] = fs2 / tau
    return f0


def _stft_frames(x, fs, frame_period, f0, nfft):
    T = len(f0)
    pad = np.pad(x, (nfft, nfft))
    frames = np.zeros((T, nfft))
    for i in range(T):
        c = i * frame_period + nfft
        w_len = int(min(max(3 * fs / f0[i], 0.02 * fs), nfft)) if f0[i] > 0 else int(0.025 * fs)
        w_len += w_len % 2
        seg = pad[c - w_len // 2: c + w_len // 2] * np.hanning(w_len)
        frames[i, :w_len] = seg
        frames[i] = np.roll(frames[i], -w_len // 2)   # centra em zero-fase
    return frames


def analyze(x: np.ndarray, fs: int, frame_period: int, n_mgc: int = 50, n_bap: int = 22,
            alpha: float = 0.55, nfft: int = 2048, force_fallback: bool = False) -> dict:
    """Devolve dict(f0, mgc, bap, lf0, vuv). `x` float [-1,1]."""
    x = np.asarray(x, dtype=np.float64)
    if pw is not None and not force_fallback:
        fp_ms = 1000.0 * frame_period / fs
        f0, t = pw.harvest(x, fs, frame_period=fp_ms)
        f0 = pw.stonemask(x, f0, t, fs)
        sp = pw.cheaptrick(x, f0, t, fs)
        ap = pw.d4c(x, f0, t, fs)
        nf = (sp.shape[1] - 1) * 2
        lm = 0.5 * np.log(np.maximum(sp, 1e-12))          # sp é potência
        mgc = logmag_to_mgc(_resample_bins(lm, nfft // 2 + 1), n_mgc, alpha)
        bap = 1.0 - bins_to_band(_resample_bins(ap, nfft // 2 + 1), fs, n_bap)
        # compensa escala (síntese usa sqrt(period) para o pulso)
    else:
        f0 = yin_f0(x, fs, frame_period)
        T = len(f0)
        frames = _stft_frames(x, fs, frame_period, f0, nfft)
        spec = np.abs(np.fft.rfft(frames, nfft, axis=1))
        lm = np.log(np.maximum(spec, 1e-8))
        # envelope: liftering cepstral (remove harmónicos)
        cep = np.fft.irfft(lm, nfft, axis=1)
        L = 60
        lift = np.zeros(nfft); lift[:L] = 1; lift[-L + 1:] = 1
        lm_s = np.fft.rfft(cep * lift, axis=1).real
        # normaliza pelo nº de amostras efetivas: ganho de |H| para excitação com var unitária
        eff = np.array([np.sqrt(np.sum(np.hanning(int(min(max(3 * fs / f, 0.02 * fs), nfft)) or 2) ** 2)) if f > 0 else
                        np.sqrt(np.sum(np.hanning(int(0.025 * fs)) ** 2)) for f in f0])
        lm_s = lm_s - np.log(eff)[:, None]
        mgc = logmag_to_mgc(lm_s, n_mgc, alpha)
        bap = _estimate_ap(spec, f0, fs, nfft, n_bap)
    lf0 = np.where(f0 > 0, np.log(np.maximum(f0, 1.0)), 0.0)
    return dict(f0=f0, lf0=lf0, vuv=(f0 > 0), mgc=mgc, bap=bap)


def _resample_bins(a, nb):
    if a.shape[1] == nb:
        return a
    src = np.linspace(0, 1, a.shape[1]); dst = np.linspace(0, 1, nb)
    return np.stack([np.interp(dst, src, r) for r in a])


def _estimate_ap(spec, f0, fs, nfft, n_bap):
    """Heurística: razão energia fora dos harmónicos / total por banda."""
    T = len(f0)
    freqs = np.arange(spec.shape[1]) * fs / nfft
    ap_bins = np.ones((T, spec.shape[1])) * 0.9
    for i in range(T):
        if f0[i] <= 0:
            continue
        ph = (freqs / f0[i]) % 1.0
        dist = np.minimum(ph, 1 - ph)                  # distância ao harmónico (em períodos de f0)
        harm = dist < 0.2
        p = spec[i] ** 2
        # suaviza no eixo da frequência por banda larga
        k = max(int(2 * f0[i] / (fs / nfft)), 3)
        ker = np.ones(k) / k
        e_h = np.convolve(p * harm, ker, "same")
        e_t = np.convolve(p, ker, "same") + 1e-20
        frac_h = np.clip(e_h / e_t, 0, 1)
        # fração esperada de bins "harmónicos" = 0.4: totalmente periódico => frac_h≈1; ruído => ≈0.4
        r = np.clip((frac_h - 0.4) / 0.6, 0, 1)
        ap_bins[i] = np.sqrt(1 - r)
    return 1.0 - bins_to_band(ap_bins, fs, n_bap)
