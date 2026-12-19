# -*- coding: utf-8 -*-
"""Duplicados de QS: são entre secções ou dentro da mesma secção?"""
import re, sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
data = open(VOICE, "rb").read()
txt = T.tsvoice_to_htsvoice(data).decode("utf-8", "replace")

# secção actual + QS por secção
sec = "?"
per = collections.defaultdict(list)   # secção -> [(nome, padrões)]
for line in txt.splitlines():
    if line.startswith("[") and line.endswith("]"):
        sec = line.strip("[]")
    m = re.match(r'QS\s+(\S+)\s*\{([^}]*)\}', line)
    if m:
        per[sec].append((m.group(1), re.findall(r'"([^"]*)"', m.group(2))))

print("QS por secção:", {k: len(v) for k, v in per.items()})

# duplicados dentro da mesma secção
for s, items in per.items():
    c = collections.Counter(n for n, _ in items)
    dups = {n: k for n, k in c.items() if k > 1}
    if dups:
        print(f"\n[{s}] {len(dups)} nomes duplicados dentro da secção")
        # quantos têm padrões divergentes (união > último)
        diverg = 0
        for n in dups:
            sets = [tuple(p) for nn, p in items if nn == n]
            if len(set(sets)) > 1:
                diverg += 1
        print(f"   ...desses, {diverg} com padrões diferentes entre ocorrências")

# nomes duplicados ENTRE secções
names_per_sec = {s: {n for n, _ in items} for s, items in per.items()}
secs = list(names_per_sec)
for i in range(len(secs)):
    for j in range(i + 1, len(secs)):
        inter = names_per_sec[secs[i]] & names_per_sec[secs[j]]
        if inter:
            print(f"\nintersecção [{secs[i]}] ∩ [{secs[j]}]: {len(inter)} nomes")
            ex = sorted(inter)[:5]
            for n in ex:
                a = [p for nn, p in per[secs[i]] if nn == n]
                b = [p for nn, p in per[secs[j]] if nn == n]
                same = a == b
                print(f"   {n}: iguais={same} ({len(a)} vs {len(b)} linhas)")

# exemplo: divergentes dentro da secção MGC
for s, items in per.items():
    c = collections.Counter(n for n, _ in items)
    for n, k in c.items():
        if k > 1:
            sets = [p for nn, p in items if nn == n]
            if len({tuple(x) for x in sets}) > 1:
                print(f"\n[{s}] {n}: {k} linhas")
                for i, p in enumerate(sets):
                    print(f"   [{i}] {p}")
                break
    else:
        continue
    break
