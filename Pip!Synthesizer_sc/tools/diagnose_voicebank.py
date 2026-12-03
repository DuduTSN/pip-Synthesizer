"""Diagnóstico do voicebank: mostra, por alias, se o pitch foi detetado.
Uso: python tools/diagnose_voicebank.py pasta_do_voicebank [alias ...]"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from core.synth import Synthesizer  # noqa: E402
from core.voicebank import DirSource, VoiceBank  # noqa: E402

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note(hz):
    if hz <= 0:
        return "—"
    m = round(69 + 12 * math.log2(hz / 440))
    return f"{NAMES[m % 12]}{m // 12 - 1}"


bank = VoiceBank(DirSource(sys.argv[1]))
synth = Synthesizer(bank)
aliases = sys.argv[2:] or list(bank.entries)[:40]
print(f"{bank.name}: {len(bank.entries)} aliases (a mostrar {len(aliases)})\n")
print(f"{'alias':<12}{'voz na vogal':>14}{'pitch':>10}{'nota':>6}  tracker")
for al in aliases:
    e = bank.lookup(al)
    if not e:
        print(f"{al:<12}não existe"); continue
    a = synth._analyze(e)
    flag = "  <-- SEM PITCH (verifique offset/cutoff/consonant)" if a.ref_f0 == 0 else \
           "  <-- pouco pitch" if a.voiced_frac < 0.5 else ""
    print(f"{al:<12}{a.voiced_frac * 100:>13.0f}%{a.ref_f0:>9.0f}Hz{note(a.ref_f0):>6}  {a.tracker}{flag}")
