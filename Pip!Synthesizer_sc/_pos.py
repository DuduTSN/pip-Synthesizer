# -*- coding: utf-8 -*-
"""Reconstrói a ordem dos campos do bloco /E a partir das perguntas 'Pos-in' (atuais e futuras)."""
import sys, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit.cli import load_voice_any

v, _ = load_voice_any(r'C:\Users\35196\Desktop\ceviomodels\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice')
qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)

sel = {n: p for n, p in qs.items() if "Pos-in" in n or "Pos_in" in n}
print(f"{len(sel)} perguntas 'Pos-in'\n")

# pares delimitador->delimitador observados nos padrões:  X<val><Y>
pair = collections.defaultdict(collections.Counter)
for n, ps in sel.items():
    for p in ps:
        for m in re.finditer(r"([@\]\[#$~^;|&%!+])([0-9]+|[?x])([@\]\[#$~^;|&%!+_\-])", p):
            pair[(m.group(1), m.group(3))][m.group(2)] += 1

print("pares (delim.inicial, delim.final) vistos nos padrões:")
for (a, b), c in sorted(pair.items()):
    vals = sorted(c)
    print(f"   {a} ... {b}   valores: {vals[:14]}{'...' if len(vals) > 14 else ''}")

print("\n--- todas as perguntas Pos-in, ordenadas pelo par de delimitadores ---")
for n in sorted(sel):
    p = sel[n]
    frag = re.findall(r"([@\]\[#$~^;|&%!+])[0-9?x]+([@\]\[#$~^;|&%!+_\-])", p[0])
    print(f"  {n}\n      {p[0]}\n      pares={frag[:6]}")
