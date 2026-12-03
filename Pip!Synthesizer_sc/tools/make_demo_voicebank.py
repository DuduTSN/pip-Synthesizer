"""Gera um voicebank sintético (vogais a e i o u) para testar o programa sem UTAU.
Uso: python tools/make_demo_voicebank.py pasta_destino"""
import os
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import lfilter

SR = 44100
FORMANTS = {"a": (800, 1200, 2600), "e": (500, 1900, 2600), "i": (300, 2300, 3000),
            "o": (500, 900, 2500), "u": (320, 800, 2500)}


def resonator(f, bw=90):
    r = np.exp(-np.pi * bw / SR)
    th = 2 * np.pi * f / SR
    return [1 - r], [1, -2 * r * np.cos(th), r * r]


def vowel(v, f0=220.0, dur=0.8):
    n = int(dur * SR)
    t = np.arange(n) / SR
    phase = np.cumsum(f0 * (1 + 0.004 * np.sin(2 * np.pi * 5 * t))) / SR
    src = 2 * (phase % 1.0) - 1                     # dente de serra = fonte glotal simples
    y = np.zeros(n)
    for f in FORMANTS[v]:
        b, a = resonator(f)
        y += lfilter(b, a, src)
    env = np.minimum(1, np.minimum(t / 0.03, (dur - t) / 0.06))
    y = y * env
    return (0.5 * y / np.abs(y).max() * 32767).astype(np.int16)


def main(dest):
    os.makedirs(dest, exist_ok=True)
    lines = []
    for v in FORMANTS:
        wavfile.write(os.path.join(dest, f"{v}.wav"), SR, vowel(v))
        # offset, consonant, cutoff (>0 = ms antes do fim, convenção UTAU), preutter, overlap
        lines.append(f"{v}.wav={v},0,60,30,40,20")
    with open(os.path.join(dest, "config.ini"), "w", encoding="utf-8") as f:
        f.write("[Voicebank]\nname=Demo Vogais\nauthor=pip!Synthesizer\n"
                "description=Voicebank sintético para testes\n\n[Oto]\n")
        f.write("\n".join(lines) + "\n")
    print("Voicebank de demonstração criado em", dest)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo_voicebank")
