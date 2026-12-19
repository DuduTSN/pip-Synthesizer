# -*- coding: utf-8 -*-
"""Para cada folha NÃO alcançada: perguntas do caminho e taxa de verdade (suspeitos)."""
import sys, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import gen_new, all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T
from tsdevkit.htsvoice import Tree

v, _ = load_voice_any(BASE)
labs = T.random_labels(3000)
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


for name in ("MGC", "BAP"):
    to, qset = T._trees(v, name)
    fo = T._FastQ(qset)
    used = set()
    for tr in to:
        if tr.leaf_only is None:
            used |= {nd.question for nd in tr.nodes.values()}
    sub = labs[:4000]
    rate = {n: sum(1 for l in sub if fo.rx[n].match(l)) / len(sub) for n in used}
    print(f"===== {name}")
    per_q_leaves = collections.Counter()
    blocked = collections.Counter()
    n_unc = 0
    for s, tr in enumerate(to):
        if tr.leaf_only is not None:
            continue
        L = all_leaves(tr)
        R = {T._leaf(tr, fo, i, l) for i, l in enumerate(labs)}
        for leaf in sorted(L - R):
            n_unc += 1
            pq = path_questions(tr, leaf)
            if not pq:
                continue
            for q, yes in pq:
                if yes and rate.get(q, 1.0) < 0.05:
                    blocked[q] += 1
            yesr = sorted((rate.get(q, 1.0), q) for q, yes in pq if yes)
            if yesr:
                per_q_leaves[yesr[0][1]] += 1
    print(f"  folhas não alcançadas: {n_unc}")
    print("  pergunta mais rara no caminho:")
    for q, c in per_q_leaves.most_common(12):
        print(f"    {c:>4} folhas  taxa={rate.get(q, -1):.4f}  {q}  => {qset.qs[q][:3]}")
    print("  perguntas raras (<5%) exigidas no caminho:")
    for q, c in blocked.most_common(12):
        print(f"    {c:>4} folhas  taxa={rate.get(q, -1):.4f}  {q}  => {qset.qs[q][:3]}")
    print()
