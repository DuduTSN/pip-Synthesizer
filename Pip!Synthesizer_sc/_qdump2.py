# -*- coding: utf-8 -*-
"""Imprime todas as perguntas de contexto L/LL/R/RR/CR (e afins) com padrões."""
import re, sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
PREF = sys.argv[2] if len(sys.argv) > 2 else None

data = open(VOICE, "rb").read()
txt = T.tsvoice_to_htsvoice(data).decode("utf-8", "replace")
qs = {}
for m in re.finditer(r"^QS\s+(\S+)\s+\{([^}]*)\}", txt, re.M):
    qs[m.group(1)] = re.findall(r'"([^"]*)"', m.group(2))

for n in sorted(qs):
    if PREF and not n.startswith(PREF):
        continue
    if re.match(r"^(L|LL|R|RR|CR|CL)-", n):
        print(f"{n} => {qs[n][:10]}")
