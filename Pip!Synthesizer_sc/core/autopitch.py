"""Escrita automática das expressões de pitch («auto pitch writer») a partir das notas.

A função `generate` devolve a mesma curva que se desenha à mão na barra por baixo do piano roll
(`core.pitchcurve`: pontos [beat, cêntimos] numa grelha de 1/24 de tempo), **relativa ao pitch de
cada nota** — o motor soma-a à nota, por isso as expressões nunca desafinam nada.

Estilos (pedido do utilizador):

    normal – só vibrato no fim das notas longas (o resto fica como está);
    cool   – vibrato + um pouco de vocal fry (voz rota) no início de cada nota;
    solid  – tom reto e firme: cada nota entra com decisão e mantém-se plana, sem vibrato;
    sweet  – estilo idol fofa: a curva começa e acaba no topo de cada nota + vibrato leve.
"""
from __future__ import annotations

import math

from core import pitchcurve as pc

STYLES = ("normal", "cool", "solid", "sweet")

VIB_RATE = 5.5      # Hz – vibrato natural
VIB_FADE = 0.15     # s – entrada do vibrato
FRY_MS = 120.0      # ms – vocal fry no início (cool)
FRY_HZ = 17.0       # Hz – tremida do fry
ENTRY_MS = 50.0     # ms – entrada firme (solid)
ENTRY_CENTS = -25.0
SWEEP_MS = 90.0     # ms – subida/descida do «topo» (sweet)
SWEEP_CENTS = 80.0


def _vib(t: float, dur: float, start: float, depth: float, rate: float = VIB_RATE) -> float:
    """Vibrato senoidal com entrada suave; nada em notas curtas."""
    if depth <= 0.0 or t < start or (dur - start) < 0.15:
        return 0.0
    a = min(1.0, (t - start) / VIB_FADE)
    return depth * a * math.sin(2.0 * math.pi * rate * (t - start))


def _cents(style: str, t: float, dur: float, tempo: float) -> float:
    """Cêntimos da curva num instante t (s desde o início da nota; dur = duração em s)."""
    if style == "cool":
        c = 0.0
        fry = FRY_MS / 1000.0
        if t < fry:                       # voz rota à entrada: queda + tremida rápida
            k = 1.0 - t / fry
            c = 40.0 * -k + 14.0 * k * math.sin(2.0 * math.pi * FRY_HZ * t)
        return c + _vib(t, dur, max(dur * 0.35, 0.20), 24.0)

    if style == "solid":                  # reto: só a entrada decidida
        g = ENTRY_MS / 1000.0
        return ENTRY_CENTS * (1.0 - t / g) if t < g else 0.0

    if style == "sweet":                  # começa e acaba no topo, vibrato leve pelo meio
        c = 0.0
        sw = SWEEP_MS / 1000.0
        if t < sw:
            c = SWEEP_CENTS * (1.0 - t / sw)
        elif dur - t < sw:
            c = SWEEP_CENTS * (1.0 - (dur - t) / sw)
        return c + _vib(t, dur, max(dur * 0.45, 0.30), 15.0, rate=6.0)

    # normal: só o vibrato do fim das notas longas
    return _vib(t, dur, max(dur * 0.55, 0.25), 18.0)


def generate(notes, tempo: float, style: str = "normal") -> list:
    """Curva de pitch da faixa para `style`: lista [[beat, cêntimos], …] (como `track.pitch`)."""
    style = style if style in STYLES else "normal"
    tempo = max(20.0, float(tempo) or 120.0)
    spb = 60.0 / tempo                       # segundos por tempo
    out: dict[int, float] = {}
    for n in sorted((n for n in notes if getattr(n, "length", 0) > 0), key=lambda n: n.start):
        dur = max(n.length * spb, 1e-3)
        i0 = int(round(n.start / pc.GRID))
        i1 = int(round((n.start + n.length) / pc.GRID))
        for i in range(i0, i1 + 1):
            t = min((i - i0) * pc.GRID * spb, dur)
            c = _cents(style, t, dur, tempo)
            if c:                           # os troços a 0 não entram: o sample() trata do resto
                out[i] = round(max(-pc.MAX_CENTS, min(pc.MAX_CENTS, c)), 2)
    return [[i * pc.GRID, out[i]] for i in sorted(out)]
