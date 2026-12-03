"""Curva de pitch desenhada à mão (em cêntimos, relativa à nota) guardada por faixa.

Guardada como pontos [beat, cêntimos] numa grelha de 1/24 de tempo. Cada traço desenhado é uma «ilha»:
fora dele a curva vale 0 (com uma pequena rampa nas pontas, para não haver cliques).
"""
from __future__ import annotations

import numpy as np

GRID = 1.0 / 24.0
MAX_CENTS = 1200.0
_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def _as_dict(points) -> dict[int, float]:
    return {int(round(b / GRID)): float(c) for b, c in points}


def _store(points: list, d: dict[int, float]):
    points[:] = [[k * GRID, round(v, 2)] for k, v in sorted(d.items())]


def paint(points: list, b0: float, c0: float, b1: float, c1: float):
    """Desenha um segmento de (b0,c0) a (b1,c1) (interpola para não deixar buracos)."""
    d = _as_dict(points)
    t0, t1 = sorted((int(round(b0 / GRID)), int(round(b1 / GRID))))
    if b1 < b0:
        c0, c1 = c1, c0
    n = max(t1 - t0, 1)
    for k in range(max(t0, 0), t1 + 1):
        a = (k - t0) / n if t1 != t0 else 1.0
        d[k] = max(-MAX_CENTS, min(MAX_CENTS, c0 + (c1 - c0) * a))
    _store(points, d)


def erase(points: list, b0: float, b1: float):
    d = _as_dict(points)
    lo, hi = sorted((int(round(b0 / GRID)), int(round(b1 / GRID))))
    for k in [k for k in d if lo <= k <= hi]:
        del d[k]
    _store(points, d)


def sample(points, beats) -> np.ndarray:
    """Cêntimos nos instantes `beats` (array). 0 fora dos traços."""
    beats = np.asarray(beats, dtype=np.float64)
    if not points:
        return np.zeros(beats.shape)
    pts = sorted(points)
    xs, ys = [], []
    run_start = 0
    for i, (b, c) in enumerate(pts):
        if i == 0 or b - pts[i - 1][0] > GRID * 1.5:   # começa um traço novo
            if i:
                xs.append(pts[i - 1][0] + GRID); ys.append(0.0)
            xs.append(b - GRID); ys.append(0.0)
        xs.append(b); ys.append(c)
    xs.append(pts[-1][0] + GRID); ys.append(0.0)
    return np.interp(beats, xs, ys, left=0.0, right=0.0)


def encode_bend(values) -> str:
    """Cêntimos → string de pitch bend do protocolo UTAU (12 bits em 2 caracteres base64 por valor)."""
    out = []
    for v in values:
        v = max(-2048, min(2047, int(v))) & 0xFFF
        out.append(_B64[v >> 6] + _B64[v & 63])
    return "".join(out)
