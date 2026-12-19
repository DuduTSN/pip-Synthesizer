# -*- coding: utf-8 -*-
"""Mostra o caminho completo da 1.ª folha inalcançável de cada estado MGC."""
import sys, os, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import transplant as T, htsvoice as H
from tsdevkit.cli import load_voice_any

v, _ = load_voice_any(r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice")
labs = T.random_labels(1500, seed=7)
to, qset = T._trees(v, "MGC")
import re


def rx_of(n):
    alts = [x for p in qset.qs[n] for x in p.split(",") if x]
    pat = "|".join("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in a)
                   for a in alts)
    return re.compile("(?:" + pat + ")\\Z", re.S)


M = {}
for n in set(q for tr in to if tr.leaf_only is None for q in (nd.question for nd in tr.nodes.values())):
    r = rx_of(n)
    M[n] = np.array([bool(r.match(l)) for l in labs])

shown = 0
for s, tr in enumerate(to):
    if tr.leaf_only is not None:
        continue
    Lf = T._all_leaves(tr)

    def leaf_of(li):
        idx = 0
        while True:
            nd = tr.nodes[idx]
            idx = nd.yes if M[nd.question][li] else nd.no
            if isinstance(idx, str):
                return H.Tree.leaf_index(idx)

    R = {leaf_of(i) for i in range(len(labs))}
    unc = Lf - R
    if not unc:
        continue
    leaf = sorted(unc)[0]

    def walk(i, acc):
        nd = tr.nodes[i]
        for ch, yes in ((nd.yes, True), (nd.no, False)):
            if isinstance(ch, str):
                if H.Tree.leaf_index(ch) == leaf:
                    return acc + [(nd.question, yes)]
            else:
                r = walk(ch, acc + [(nd.question, yes)])
                if r:
                    return r
        return None

    path = walk(0, [])
    print(f"estado {s+1}, folha {leaf}, {len(path)} perguntas no caminho:")
    ok = np.ones(len(labs), bool)
    for k, (q, yes) in enumerate(path):
        m = M[q]
        okk = ok & (m if yes else ~m)
        alts = [x for p in qset.qs[q] for x in p.split(",") if x]
        br = "sim " if yes else "nao "
        print(f"  {k:2d} {q:<48} ramo {br} cumul {ok.sum():6d} -> {okk.sum():6d}  pat={alts[:3]}")
        if okk.sum() == 0 and ok.sum() > 0:
            ex = [labs[i] for i in np.where(ok)[0][:2]]
            print("       ^^ labels que satisfaziam o prefixo (todas violam esta pergunta):")
            for e in ex:
                print("        ", e[:150])
        ok = okk
    print()
    shown += 1
    if shown >= 2:
        break
