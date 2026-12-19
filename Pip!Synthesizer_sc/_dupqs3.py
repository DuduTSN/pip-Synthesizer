# -*- coding: utf-8 -*-
"""Os 5 duplicados com listas diferentes: conjuntos de padrões iguais?"""
import re, sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
txt = T.tsvoice_to_htsvoice(open(VOICE, "rb").read()).decode("utf-8", "replace")
items = []
for m in re.finditer(r'QS\s+(\S+)\s*\{([^}]*)\}', txt):
    items.append((m.group(1), tuple(re.findall(r'"([^"]*)"', m.group(2)))))

by = collections.defaultdict(list)
for n, p in items:
    by[n].append(p)

n_diff = 0
for n, ps in by.items():
    if len(ps) > 1 and len(set(ps)) > 1:
        n_diff += 1
        sets = [set(x) for x in ps]
        union = set.union(*sets)
        inter = set.intersection(*sets)
        print(f"{n}: {len(ps)} listas, união={len(union)} interseção={len(inter)} "
              f"mesmo_conjunto={all(s == union for s in sets)}")
print(f"\ntotal com listas diferentes: {n_diff}")
