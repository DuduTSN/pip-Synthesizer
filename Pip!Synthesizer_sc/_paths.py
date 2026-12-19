# -*- coding: utf-8 -*-
"""Mostra o caminho completo (condições) de folhas inalcançáveis de BAP/MGC."""
import sys, re
import numpy as np
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T
from tsdevkit.htsvoice import Tree

v, _ = load_voice_any(BASE)
labs = T.random_labels(20000)
print(f"{len(labs)} labels\n")


def path_questions(tr, target):
    found = []

    def walk(i, acc):
        nd = tr.nodes[i]
        for ch, yes in ((nd.no, False), (nd.yes, True)):
            a = acc + [(nd.question, yes)]
            if isinstance(ch, str):
                if Tree.leaf_index(ch) == target:
                    found.append(a)
            else:
                walk(ch, a)
    walk(0, [])
    return found[0] if found else []


for name in ("BAP", "MGC"):
    to, qset = T._trees(v, name)
    fo = T._FastQ(qset)
    print(f"===== {name}")
    shown = 0
    for s, tr in enumerate(to):
        if tr.leaf_only is not None:
            continue
        L = all_leaves(tr)
        R = {T._leaf(tr, fo, i, l) for i, l in enumerate(labs)}
        for leaf in sorted(L - R):
            if shown >= 4:
                break
            shown += 1
            pq = path_questions(tr, leaf)
            print(f"  estado {s+2} folha {leaf}:")
            for q, yes in pq:
                print(f"     {'SIM' if yes else 'NÃO'}  {q}  => {qset.qs[q]}")
            print()
        if shown >= 4:
            break
    print()
