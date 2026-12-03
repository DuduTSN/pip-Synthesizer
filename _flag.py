# -*- coding: utf-8 -*-
"""Que valores o 1.º carácter do label (categoria do fonema central) pode tomar?"""
import sys
sys.path.insert(0, r'C:\Users\35196\Desktop\pip_synth1\vendor')
from tsdevkit.cli import load_voice_any

PATHS = [
    r'C:\Users\35196\Desktop\pip_synth1\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice',
    r'C:\Users\35196\Desktop\pip_synth1\vozes_cevio_testadas\dudu_m603_cevio.tsvoice',
]
for p in PATHS:
    try:
        v, _ = load_voice_any(p)
    except Exception as e:
        print("!!", p, e); continue
    qs = {}
    qs.update(v.duration_qs.qs)
    for s in v.streams.values():
        qs.update(s.questions.qs)
    print(f"\n===== {p.split(chr(92))[-1]}  ({len(qs)} perguntas)")
    for n in sorted(qs):
        head = [x for x in qs[n] if len(x) > 1 and x[1] == "@" and x[0] not in "*"]
        if head:
            print(f"   {n}  => {qs[n]}")
