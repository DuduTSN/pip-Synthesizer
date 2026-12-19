# -*- coding: utf-8 -*-
"""Cobertura final: gerador original vs `transplant.random_labels` atual."""
import sys, time
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import gen_old, all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T

v, _ = load_voice_any(BASE)
streams = {n: T._trees(v, n) for n in ("MGC", "BAP", "DUR")}
qsets = {n: q for n, (t, q) in streams.items()}


def cov(labs):
    out = {}
    for name, (to, _) in streams.items():
        fo = T._FastQ(qsets[name])
        tc = tl = 0
        for tr in to:
            if tr.leaf_only is not None:
                tl += 1; tc += 1; continue
            L = all_leaves(tr)
            R = {T._leaf(tr, fo, i, l) for i, l in enumerate(labs)}
            tc += len(R & L); tl += len(L)
        out[name] = (tc, tl)
    return out


for tag, gen in (("ORIGINAL", gen_old), ("NOVO", T.random_labels)):
    for n in (3000,):
        t0 = time.time(); labs = gen(n); t1 = time.time()
        c = cov(labs); t2 = time.time()
        s = "  ".join(f"{k} {a}/{b} ({100*a/b:.1f}%)" for k, (a, b) in c.items())
        print(f"{tag:<9} n={n:<6} {s}   [gen {t1-t0:.0f}s, cov {t2-t1:.0f}s, {len(labs)} labels]")

# sanity: o campo Copt foi mesmo variado?
labs = T.random_labels(300, seed=3)
import re, collections
c = collections.Counter(re.search(r"\^(\d\d)_\d\d~\d\d-", l).group(1) for l in labs)
print("\nCopt na sonda:", dict(sorted(c.items())))
