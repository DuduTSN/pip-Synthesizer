# -*- coding: utf-8 -*-
"""QS duplicados no voicebank: onde aparecem e se os padrões diferem."""
import re, sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
data = open(VOICE, "rb").read()
txt = T.tsvoice_to_htsvoice(data).decode("utf-8", "replace")

# separa por secção [STREAM] / blocos
occ = collections.defaultdict(list)
for m in re.finditer(r"^QS\s+(\S+)\s+\{([^}]*)\}", txt, re.M):
    occ[m.group(1)].append(re.findall(r'"([^"]*)"', m.group(2)))

dups = {n: v for n, v in occ.items() if len(v) > 1}
print(f"nomes duplicados: {len(dups)}")
diff = 0
for n, v in list(dups.items()):
    same = all(x == v[0] for x in v)
    if not same:
        diff += 1
        if diff <= 12:
            print(f"\n{n}: {len(v)} ocorrências, padrões DIFEREM")
            for i, x in enumerate(v):
                print(f"   [{i}] {x[:8]}{'...' if len(x) > 8 else ''}  (n={len(x)})")
print(f"\nduplicados com padrões diferentes: {diff} / {len(dups)}")

# exemplo concreto
n = "C-Phone_Boin_or_N_with_both_OK_and_Option1"
print(f"\n{n}: {len(occ.get(n, []))} ocorrências")
for i, x in enumerate(occ.get(n, [])):
    print(f"   [{i}] {x}")

# onde estão as QS: secção mais próxima
print("\nsecções que contêm QS:")
secs = collections.Counter()
cur = "?"
for line in txt.splitlines():
    if line.startswith("[") and line.endswith("]"):
        cur = line
    elif line.startswith("QS "):
        secs[cur] += 1
print(dict(secs))
