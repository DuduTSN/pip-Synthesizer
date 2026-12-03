"""Extração de features e vetores de observação (estático + delta + delta-delta)."""
from __future__ import annotations
import os
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from . import vocoder

WINDOWS = [np.array([1.0]), np.array([-0.5, 0.0, 0.5]), np.array([1.0, -2.0, 1.0])]


def load_wav(path: str, fs: int) -> np.ndarray:
    sr, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x.astype(np.float64) / np.iinfo(x.dtype).max
    elif x.dtype.kind == "u":
        x = (x.astype(np.float64) - 128) / 128
    else:
        x = x.astype(np.float64)
    if x.ndim > 1:
        x = x.mean(1)
    if sr != fs:
        from math import gcd
        g = gcd(sr, fs)
        x = resample_poly(x, fs // g, sr // g)
    return x


def extract(wav_path: str, fs=48000, frame_period=240, n_mgc=50, n_bap=22, alpha=0.55,
            cache=True, force_fallback=False) -> dict:
    cpath = wav_path + f".feat_{fs}_{frame_period}_{n_mgc}_{n_bap}{'_fb' if (force_fallback or vocoder.pw is None) else '_pw'}.npz"
    if cache and os.path.exists(cpath) and os.path.getmtime(cpath) >= os.path.getmtime(wav_path):
        d = np.load(cpath)
        return {k: d[k] for k in d.files}
    x = load_wav(wav_path, fs)
    a = vocoder.analyze(x, fs, frame_period, n_mgc, n_bap, alpha, force_fallback=force_fallback)
    a = {k: np.asarray(v) for k, v in a.items()}
    if cache:
        try:
            np.savez(cpath, **a)
        except OSError:
            pass
    return a


def obs_vectors(static: np.ndarray, windows=WINDOWS) -> np.ndarray:
    """(T, D) -> (T, nw*D) ordem [janela0 | janela1 | ...], zero-pad nas bordas."""
    T, D = static.shape
    outs = []
    for w in windows:
        off = len(w) // 2
        o = np.zeros_like(static)
        for a, c in enumerate(w):
            if c == 0:
                continue
            sh = a - off
            lo, hi = max(0, -sh), min(T, T - sh)
            o[lo:hi] += c * static[lo + sh:hi + sh]
        outs.append(o)
    return np.concatenate(outs, axis=1)


def obs_vectors_msd(static: np.ndarray, voiced: np.ndarray, windows=WINDOWS) -> np.ndarray:
    """Igual, mas deltas calculados só dentro de segmentos voiced contínuos."""
    out = np.zeros((len(static), len(windows) * static.shape[1]))
    t, T = 0, len(static)
    while t < T:
        if not voiced[t]:
            t += 1
            continue
        e = t
        while e < T and voiced[e]:
            e += 1
        out[t:e] = obs_vectors(static[t:e], windows)
        t = e
    return out
