# -*- coding: utf-8 -*-
"""Smoke test: novas labels da sonda (códigos, cresc/decres, tempos, tamanhos)."""
import sys, os, re, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import transplant as T

labs = T.random_labels(600, seed=7)
print(f"labels geradas: {len(labs)}")

# 1. códigos variados no cabeçalho
code = collections.Counter()
for l in labs[:20000]:
    m = re.search(r"_(\d\d)%%(\d\d)\^(\d\d)_(\d\d)~(\d\d)-", l)
    m = re.search(r"_(\d\d)%.(\d\d)\^", l) or re.search(r"_(\d\d)%(\d\d)\^(\d\d)_(\d\d)~(\d\d)-", l)
    if m:
        code[m.group(0)] += 1
print("blocos de código (top 8):", code.most_common(8))

# 2. dinâmica: campo Dynamic nunca deve ser c/d; cauda deve ter !N~ e &N&
bad = [l for l in labs if re.search(r"-(c|d)\^", l)]
print(f"labels com Dynamic=c/d (deve ser 0): {len(bad)}")
dec = sum(1 for l in labs if re.search(r"!\d+~", l))
cre = sum(1 for l in labs if re.search(r"&\d+&", l))
print(f"labels com decrescendo (!N~): {dec}   com crescendo (&N&): {cre}")

# 3. tempos e len_cs
tempos = collections.Counter()
lens = set()
for l in labs:
    m = re.search(r"~(\d+)!1@(\d+)#", l)
    if m:
        tempos[int(m.group(1))] += 1
        lens.add(int(m.group(2)))
print(f"tempos distintos: {len(tempos)}  min={min(tempos)} max={max(tempos)}")
print(f"len_cs distintos: {len(lens)}  min={min(lens)} max={max(lens)}")
need = {123, 124, 125, 126}
print(f"123..126 cobertos: {sorted(need & lens)}")

# 4. pares de delimitadores em falta (repetir o teste do _pairs2)
DELIM = set("]!@#$%^&*~_[]{}()|+-=;")

def have_pairs(s):
    out = set()
    for i, c in enumerate(s):
        if c in DELIM and c != "*":
            for j in range(i + 1, len(s)):
                d = s[j]
                if d in DELIM and d != "*":
                    mid = s[i + 1:j]
                    if mid and re.fullmatch(r"[0-9x?]+", mid):
                        out.add((c, d))
                    break
    return out

hp = set()
for l in labs[:5000]:
    hp |= have_pairs(l)
print("pares presentes:", len(hp), " tem @..$:", ("@", "$") in hp, " tem +..=", ("+", "=") in hp)
