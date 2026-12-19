# -*- coding: utf-8 -*-
"""Todos os padrões de QS que contêm '$' (para localizar o campo @..$ do accent)."""
import re, sys, os, glob, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

files = [sys.argv[1]] if len(sys.argv) > 1 else glob.glob(r"C:\Users\35196\Desktop\ceviomodels\*.tsvoice")
print("voicebanks:", len(files))

seen = {}
for f in files:
    try:
        txt = T.tsvoice_to_htsvoice(open(f, "rb").read()).decode("utf-8", "replace")
    except Exception as e:
        print("erro", f, e); continue
    for m in re.finditer(r'QS\s+(\S+)\s*\{([^}]*)\}', txt):
        for p in re.findall(r'"([^"]*)"', m.group(2)):
            if "$" in p and "@" in p:
                seen.setdefault(p, set()).add(m.group(1))

print(f"padrões com @ e $: {len(seen)}")
for p in sorted(seen):
    print(f"  {p!r}   ->  {sorted(seen[p])[:4]}")

# também: padrões com '$' mas sem '@'
print("\npadrões com $ e sem @ (amostra):")
c = 0
for f in files[:6]:
    try:
        txt = T.tsvoice_to_htsvoice(open(f, "rb").read()).decode("utf-8", "replace")
    except Exception:
        continue
    for m in re.finditer(r'QS\s+(\S+)\s*\{([^}]*)\}', txt):
        for p in re.findall(r'"([^"]*)"', m.group(2)):
            if "$" in p and "@" not in p:
                if p not in seen:
                    seen[p] = set()
                    print(f"  {p!r}  -> {m.group(1)}")
                    c += 1
                    if c > 40:
                        sys.exit(0)
