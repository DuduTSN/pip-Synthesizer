# -*- coding: utf-8 -*-
"""Cobertura de folhas vs nº de scores (gerador atual vs melhorado)."""
import sys, time
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import gen_old, gen_new, all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T

v, _ = load_voice_any(BASE)
streams = {n: T._trees(v, n) for n in ("MGC", "BAP", "DUR")}
fast = {n: T._FastQ(q) for n, (t, q) in streams.items()}


def cov(labs, qsets):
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


if __name__ == "__main__":
    qsets = {n: q for n, (t, q) in streams.items()}
    from tsdevkit import transplant as Tp
    for tag, gen in (("NOVO", Tp.random_labels),):
        for n in (3000, 10000, 30000):
            t0 = time.time(); labs = gen(n); t1 = time.time()
            c = cov(labs, qsets); t2 = time.time()
            s = "  ".join(f"{k} {a}/{b} ({100*a/b:.1f}%)" for k, (a, b) in c.items())
            print(f"{tag:<6} n={n:<6} {s}   [gen {t1-t0:.0f}s, cov {t2-t1:.0f}s, {len(labs)} labels]")
            sys.stdout.flush()
            del labs
