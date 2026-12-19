# -*- coding: utf-8 -*-
"""Mapeia cada pergunta 'Pos-in' ao par de delimitadores e verifica se os nossos labels o produzem."""
import sys, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import gen_new
from tsdevkit.cli import load_voice_any

v, _ = load_voice_any(r'C:\Users\35196\Desktop\ceviomodels\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice')
qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)

labs = gen_new(800)
# todos os pares <delim><números><delim> existentes nos nossos labels
have = collections.Counter()
for l in labs:
    for m in re.finditer(r"([@\]\[#$~^;|&%!+])([0-9]+)([\]=@$[~^;|&%!+_\-])", l):
        have[(m.group(1), m.group(3))] += 1

rows = []
for n, ps in sorted(qs.items()):
    if "Pos-in" not in n:
        continue
    m = re.search(r"([@\]\[#$~^;|&%!+])([0-9]+|\?)\?*([\]=@$[~^;|&%!+_\-])", ps[0])
    if not m:
        rows.append((n, "?", False)); continue
    pair = (m.group(1), m.group(3))
    rows.append((n, "".join(pair), have.get(pair, 0) > 0))

w = max(len(r[0]) for r in rows)
ok = bad = 0
for n, pair, h in rows:
    ok += h; bad += not h
    print(f"  {'OK ' if h else 'FALTA'} {n:<{w}}  par={pair:<4}  ocorrências_nossas={have.get(tuple(pair), 0)}")
print(f"\n{ok} com par presente nos nossos labels, {bad} sem")
print("\npares que os nossos labels produzem:")
for k, c in sorted(have.items()):
    print("   ", "".join(k), c)
