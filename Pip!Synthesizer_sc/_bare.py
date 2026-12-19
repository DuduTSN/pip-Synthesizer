# -*- coding: utf-8 -*-
"""Padrões sem wildcard: só fazem sentido com matching por substring."""
import re, sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
txt = T.tsvoice_to_htsvoice(open(VOICE, "rb").read()).decode("utf-8", "replace")

qs = {}
for m in re.finditer(r'QS\s+(\S+)\s*\{([^}]*)\}', txt):
    qs.setdefault(m.group(1), []).extend(re.findall(r'"([^"]*)"', m.group(2)))

bare = []          # sem * nem ?
one_side = []      # só wildcard de um lado (fullmatch exige o resto da label)
for n, pats in qs.items():
    for p in pats:
        if "*" not in p and "?" not in p:
            bare.append((n, p))
        elif not (p.startswith("*") and p.endswith("*")) and "*" in p:
            one_side.append((n, p))

print(f"padrões SEM wildcard: {len(bare)}")
for n, p in bare[:30]:
    print(f"   {n}  =>  {p!r}")

print(f"\npadrões com wildcard só de um lado (ou sem): {len(one_side)}")
for n, p in one_side[:30]:
    print(f"   {n}  =>  {p!r}")

# padrões com '?' no início/fim (fullmatch: ? ocupa 1 char da label inteira)
q_edge = [(n, p) for n, pats in qs.items() for p in pats
          if p and (p[0] == "?" or p[-1] == "?") and "*" not in p]
print(f"\npadrões com ? nas pontas e sem *: {len(q_edge)}")
for n, p in q_edge[:20]:
    print(f"   {n}  =>  {p!r}")
