# -*- coding: utf-8 -*-
"""Dataset sintético mínimo para testar `tsdevkit qc|train|finetune|transplant`."""
import json
import os
import sys
import numpy as np
from scipy.io import wavfile

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get("TEMP", "."), "hts_demo")
os.makedirs(OUT, exist_ok=True)

FS = 48000
TEMPO = 120
PHRASES = [
    ["あ", "い", "う", "え", "お"],
    ["か", "き", "く", "け", "こ"],
    ["さ", "し", "す", "せ", "そ"],
    ["な", "に", "ぬ", "ね", "の"],
    ["ま", "み", "む", "め", "も"],
    ["や", "ゆ", "よ", "ら", "り"],
    ["る", "れ", "ろ", "わ", "を"],
    ["が", "ぎ", "ぐ", "げ", "ご"],
    ["ば", "び", "ぶ", "べ", "ぼ"],
    ["ぱ", "ぴ", "ぷ", "ぺ", "ぽ"],
    ["しゃ", "しゅ", "しょ", "ちゃ", "ちゅ"],
    ["にゃ", "にゅ", "にょ", "りゃ", "りゅ"],
]

# formantes por vogal aproximados (Hz) – dá timbre distinto por fonema
V = {"a": (800, 1200), "i": (300, 2300), "u": (350, 1400), "e": (500, 1900), "o": (450, 900)}


def vowel_of(lyric):
    for ch in lyric:
        if ch in V:
            return ch
    return "a"


def render(notes, spq):
    """sintetiza uma frase com F0 seguindo as notas e envelope por vogal"""
    lead, tail = 0.35, 0.45
    total = lead + sum(n["len"] for n in notes) * spq + tail
    x = np.zeros(int(total * FS))
    t0 = lead
    for n in notes:
        dur = n["len"] * spq
        ns = int(dur * FS)
        if n["pitch"] is None:
            t0 += dur
            continue
        f0 = 440.0 * 2 ** ((n["pitch"] - 69) / 12)
        t = np.arange(ns) / FS
        f1, f2 = V[vowel_of(n["lyric"])]
        sig = np.zeros(ns)
        k = 1
        while k * f0 < 7000:
            g = (1.0 / k) * (1.0 / (1.0 + ((k * f0 - f1) / 350.0) ** 2) + 0.35 / (1.0 + ((k * f0 - f2) / 500.0) ** 2))
            sig += g * np.sin(2 * np.pi * k * f0 * t + 0.3 * k)
            k += 1
        env = np.minimum(1.0, np.minimum(t / 0.03, (dur - t) / 0.04).clip(0, 1) * 1.0)
        i0 = int(t0 * FS)
        x[i0:i0 + ns] += sig * env * 0.25
        t0 += dur
    # ruído de fundo leve + sem clipping
    rng = np.random.default_rng(1)
    x += rng.normal(0, 0.0008, len(x))
    pk = np.abs(x).max()
    if pk > 0.9:
        x *= 0.9 / pk
    return x


for i, ph in enumerate(PHRASES, 1):
    spq = 60.0 / TEMPO
    notes = [{"pitch": 60 + (j * 2) % 12, "len": 1, "lyric": lyr} for j, lyr in enumerate(ph)]
    notes.append({"pitch": None, "len": 1, "lyric": "R"})
    sc = {"tempo": TEMPO, "beat": "4/4", "key": 0, "notes": notes}
    json.dump(sc, open(os.path.join(OUT, f"frase{i:02d}.json"), "w", encoding="utf-8"), ensure_ascii=False)
    x = render(notes, spq)
    wavfile.write(os.path.join(OUT, f"frase{i:02d}.wav"), FS, (x * 32767).astype(np.int16))

tot = sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT) if f.endswith(".wav"))
print(f"{len(PHRASES)} pares em {OUT}  ({tot/1024/1024:.1f} MB)")
