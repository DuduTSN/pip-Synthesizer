# -*- coding: utf-8 -*-
"""Lista perguntas relacionadas com staccato/accento/crescendo/decrescendo/dinâmica."""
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

rx = re.compile(r"Stac|Acc|Cres|Decre|Doub|Tie|Slur|Vibr|Dyn|Len_Sec|Song_Len", re.I)
seen = set()
for n in sorted(qs):
    if rx.search(n) and n not in seen:
        seen.add(n)
        pats = [x for v in qs[n] for x in v]
        print(f"{n} => {pats[:6]}{' ...' if len(pats) > 6 else ''}")
print(f"\ntotal: {len(seen)}")
