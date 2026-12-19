# -*- coding: utf-8 -*-
"""Procura em TODOS os voicebanks perguntas sobre o 1.º carácter do label."""
import sys, glob, os, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit.cli import load_voice_any

files = glob.glob(r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\**\*.tsvoice', recursive=True) + \
        glob.glob(r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\**\*.htsvoice', recursive=True)
seen = collections.Counter()
for p in sorted(set(files)):
    try:
        v, _ = load_voice_any(p)
    except Exception as e:
        print("!!", os.path.basename(p), e); continue
    qs = {}
    qs.update(v.duration_qs.qs)
    for s in v.streams.values():
        qs.update(s.questions.qs)
    for n, ps in qs.items():
        for x in ps:
            if len(x) > 1 and x[1] == "@" and x[0] not in "*":
                seen[(x[0], n)] += 1
    print(f"{os.path.basename(p):<40} {len(qs):>5} perguntas")

print("\n--- padrões iniciais '<letra>@' encontrados ---")
byl = collections.defaultdict(set)
for (ch, n), c in seen.items():
    byl[ch].add(n)
for ch in sorted(byl):
    print(f"  {ch!r}@  usado em {len(byl[ch])} perguntas: {sorted(byl[ch])[:8]}")
