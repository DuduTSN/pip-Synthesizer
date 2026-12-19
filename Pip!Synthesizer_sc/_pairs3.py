# -*- coding: utf-8 -*-
"""Inventário: que perguntas usam cada par de delimitadores (faltam @..$ e +..=)."""
import re, sys, os, glob, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

args = [a for a in sys.argv[1:] if a.lower().endswith((".tsvoice", ".htsvoice"))]
files = args or glob.glob(r"C:\Users\35196\Desktop\ceviomodels\*.tsvoice")
want = [a for a in sys.argv[1:] if not a.lower().endswith((".tsvoice", ".htsvoice"))] or ["@", "+"]
DELIM = set("]!@#$%^&*~_[]{}()|+-=;")

def pairs_of(p):
    """pares (abre, fecha) com miolo [0-9x?/]{1,8} numa wildcard-bounded."""
    out = set()
    for i, c in enumerate(p):
        if c in DELIM:
            for j in range(i + 1, min(i + 12, len(p))):
                d = p[j]
                if d in DELIM:
                    mid = p[i + 1:j]
                    if mid and re.fullmatch(r"[0-9x?/]{1,8}", mid):
                        out.add((c, d, mid))
                    break
    return out

qs = {}
for f in files:
    try:
        txt = T.tsvoice_to_htsvoice(open(f, "rb").read()).decode("utf-8", "replace")
    except Exception:
        continue
    for m in re.finditer(r'QS\s+(\S+)\s*\{([^}]*)\}', txt):
        for p in re.findall(r'"([^"]*)"', m.group(2)):
            qs.setdefault(m.group(1), set()).add(p)

by_pair = collections.defaultdict(list)
for n, pats in qs.items():
    for p in pats:
        for a, b, mid in pairs_of(p):
            by_pair[(a, b)].append((n, p))

for pair in sorted(by_pair):
    if pair[0] not in want and pair[1] not in want:
        continue
    names = sorted({n for n, _ in by_pair[pair]})
    ex = sorted({p for _, p in by_pair[pair]})[:3]
    print(f"{pair[0]}..{pair[1]}: {len(names)} perguntas -> {names[:6]}")
    for e in ex:
        print(f"      {e!r}")

# perguntas root_*
print("\nroot_*:")
for n in sorted(qs):
    if n.startswith("root_"):
        print(f"  {n}: {sorted(qs[n])[:6]}")
