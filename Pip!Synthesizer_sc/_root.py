# -*- coding: utf-8 -*-
"""Por estado: pergunta raiz, tamanho do subárvore 'sim' e cobertura pelos geradores."""
import sys
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import gen_old, gen_new, all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T
from tsdevkit import htsvoice as H

v, _ = load_voice_any(BASE)

print("perguntas raiz presentes:")
roots = set()
for s in v.streams.values():
    for tr in s.trees:
        if tr.leaf_only is None:
            roots.add(tr.nodes[0].question)
if v.duration_tree.leaf_only is None:
    roots.add(v.duration_tree.nodes[0].question)
for r in sorted(roots):
    print("   ", r)


def subtree(tr, want_yes=True):
    out = set()
    start = tr.nodes[0].yes if want_yes else tr.nodes[0].no

    def rec(x):
        if isinstance(x, str):
            out.add(H.Tree.leaf_index(x))
            return
        n = tr.nodes[x]
        rec(n.no)
        rec(n.yes)
    rec(start)
    return out


L_old, L_new = gen_old(2000), gen_new(2000)
for name in ("MGC", "BAP", "DUR"):
    to, qo = T._trees(v, name)
    fo, fn = T._FastQ(qo), T._FastQ(qo)
    print(f"\n== {name}")
    for s, tr in enumerate(to):
        if tr.leaf_only is None:
            rq = tr.nodes[0].question
            yes = subtree(tr, True)
            allL = all_leaves(tr)
            cov_o = {T._leaf(tr, fo, i, l) for i, l in enumerate(L_old)} & allL
            cov_n = {T._leaf(tr, fn, i, l) for i, l in enumerate(L_new)} & allL
            print(f"  estado {s+2}: raiz={rq}")
            print(f"      folhas={len(allL)}  subárvore SIM={len(yes)} ({100*len(yes)/len(allL):.0f}%)  "
                  f"SIM coberta: antigo {len(cov_o & yes)}/{len(yes)}  novo {len(cov_n & yes)}/{len(yes)}")
            print(f"      cobertura total: antigo {len(cov_o)}/{len(allL)}  novo {len(cov_n)}/{len(allL)}")
        else:
            print(f"  estado {s+2}: leaf_only")
