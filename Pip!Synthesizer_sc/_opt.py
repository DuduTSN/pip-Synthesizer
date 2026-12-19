# -*- coding: utf-8 -*-
"""Explora as perguntas do CeVIO que testam os campos do cabeçalho (OK/Option)."""
import sys, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit.cli import load_voice_any

v, _ = load_voice_any(r'C:\Users\35196\Desktop\ceviomodels\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice')
qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)

print("== todas as perguntas cujos padrões contêm 'Option' ou 'Natural' ou 'OK'")
for n in sorted(qs):
    if re.search(r"Option|Natural|_OK|OK_", n):
        print("  ", n, "=>", qs[n])

print("\n== campos do cabeçalho testados: fragmentos entre delimitadores do head")
# head: @ ^ - + = _ % ^ _ ~ - ! [ $ ]
FRAG = re.compile(r"(?<=[@^=_%~])\*?([0-9A-Fx?]{2})(?=[_^%~-])")
cnt = collections.Counter()
for n, ps in qs.items():
    for p in ps:
        for m in re.finditer(r"\^([0-9A-F?x]{2})_", p):
            cnt["Copt=" + m.group(1)] += 1
        for m in re.finditer(r"%([0-9A-F?x]{2})\^", p):
            cnt["Lopt=" + m.group(1)] += 1
        for m in re.finditer(r"_([0-9A-F?x]{2})~", p):
            cnt["Ropt=" + m.group(1)] += 1
        for m in re.finditer(r"~([0-9A-F?x]{2})-", p):
            cnt["RRok=" + m.group(1)] += 1
        for m in re.finditer(r"_([0-9A-F?x]{2})%", p):
            cnt["LLok=" + m.group(1)] += 1
for k, c in sorted(cnt.items()):
    print("  ", k, c)

print("\n== perguntas que testam o bloco 'voiced' / head com ^.._ ")
for n in sorted(qs):
    if any(re.search(r"\^[0-9A-F?x]{2}_", p) for p in qs[n]):
        print("  ", n, "=>", qs[n])
