# -*- coding: utf-8 -*-
"""Padrões completos das perguntas Dynamic / Cres / Decre / Stac / Acc."""
import re, sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
data = open(VOICE, "rb").read()
txt = T.tsvoice_to_htsvoice(data).decode("utf-8", "replace")
qs = {}
for m in re.finditer(r"^QS\s+(\S+)\s+\{([^}]*)\}", txt, re.M):
    qs.setdefault(m.group(1), []).append(re.findall(r'"([^"]*)"', m.group(2)))

rx = re.compile(r"Dynamic|Cres|Decre|Stac|Acc_", re.I)
for n in sorted(qs):
    if rx.search(n):
        pats = [x for v in qs[n] for x in v]
        seen, out = set(), []
        for p in pats:
            if p not in seen:
                seen.add(p); out.append(p)
        print(f"{n}  ({len(out)}) => {out}")
