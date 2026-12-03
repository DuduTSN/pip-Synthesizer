# -*- coding: utf-8 -*-
"""Cobertura de folhas de um voicebank com o gerador actual.  Uso: _ab.py <voice> [n]"""
import sys, time
sys.path.insert(0, r'C:\Users\35196\Desktop\pip_synth1\vendor')
sys.path.insert(0, r'C:\Users\35196\Desktop\pip_synth1')
from _cov import all_leaves
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T

VOICE = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 3000

v, _ = load_voice_any(VOICE)
labs = T.random_labels(N)
print(f"{VOICE.split(chr(92))[-1]}  {len(labs)} labels")
for name in ("MGC", "BAP", "DUR", "LF0"):
    try:
        to, qset = T._trees(v, name)
    except Exception:
        continue
    fo = T._FastQ(qset)
    tc = tl = 0
    t0 = time.time()
    for tr in to:
        if tr.leaf_only is not None:
            tl += 1; tc += 1; continue
        L = all_leaves(tr)
        R = {T._leaf(tr, fo, i, l) for i, l in enumerate(labs)}
        tc += len(R & L); tl += len(L)
    print(f"   {name}: {tc}/{tl} ({100*tc/tl:.1f}%)   [{time.time()-t0:.0f}s]")
    sys.stdout.flush()
