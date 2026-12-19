# -*- coding: utf-8 -*-
"""Que pares de delimitadores (d1..d2) das perguntas do CeVIO faltam no nosso label?"""
import re, sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T
from tsdevkit import score as S, labels as L

# ---- 1. todas as perguntas (m603) ------------------------------------------
data = open(r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice", "rb").read()
txt = T.tsvoice_to_htsvoice(data).decode("utf-8", "replace")
qs = {}
for m in re.finditer(r'^QS\s+(\S+)\s+\{([^}]*)\}', txt, re.M):
    qs[m.group(1)] = re.findall(r'"([^"]*)"', m.group(2))
print(f"{len(qs)} perguntas")

# ---- 2. um label real do nosso gerador -------------------------------------
sc = S.Score(120, (4, 4), 0)
p = 60
for g in range(3):
    for n in range(6):
        sc.notes.append(S.Note(p, 1, ["あ", "か", "ん", "が", "し", "ー"][n % 6])); p += 3
    sc.notes.append(S.Note(None, 1, "R"))
lab = L.score_to_labels(sc)[1][0][1]
print("label de exemplo:\n", lab, "\n")

DELIM = set("]!@#$%^&*~_[]{}()|+-=;")     # delimitadores do formato ( '*' aqui = literal )


def fields(pat):
    """pares (d1, d2) com só dígitos/xx/? entre eles num padrão."""
    out = set()
    # remove comodines de extremo para olhar o miolo
    for i, c in enumerate(pat):
        if c in DELIM and c != "*":
            for j in range(i + 1, len(pat)):
                d = pat[j]
                if d in DELIM and d != "*":
                    mid = pat[i + 1:j]
                    if mid and re.fullmatch(r"[0-9x?]+", mid):
                        out.add((c, d))
                    break                # só o par imediato à esquerda
    return out


need = collections.defaultdict(set)
for n, ps in qs.items():
    for p_ in ps:
        for pr in fields(p_):
            need[pr].add(n)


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


hp = have_pairs(lab)
missing = {pr: ns for pr, ns in need.items() if pr not in hp}
print(f"pares que as perguntas precisam: {len(need)}   em falta no nosso label: {len(missing)}")
for (c, d), ns in sorted(missing.items()):
    print(f"  EM FALTA {c}..{d}   {len(ns):3d} perguntas   ex.: {sorted(ns)[:4]}")
print("\ntodos os pares necessários:")
for (c, d), ns in sorted(need.items()):
    mark = "  <-- FALTA" if (c, d) in missing else ""
    print(f"  {c}..{d}  {len(ns):3d}  {sorted(ns)[:3]}{mark}")

# ---- 3. padrões sem '*' no fim (mudam com matching sem ancoragem) ----------
noend = sorted({p_ for ps in qs.values() for p_ in ps if not p_.endswith("*")})
print(f"\npadroes sem '*' no fim: {len(noend)}")
for p_ in noend[:20]:
    print("   ", repr(p_))
