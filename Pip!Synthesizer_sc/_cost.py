# -*- coding: utf-8 -*-
"""Custo de cada pergunta nunca-verdadeira: nº de folhas que exigem o ramo 'sim' dela."""
import sys, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import gen_new, all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T
from tsdevkit import htsvoice as H

v, _ = load_voice_any(BASE)
qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)
qo = H.QuestionSet(qs)
labs = gen_new(3000)
never = {x for x in qs if not any(qo.match(x, l) for l in labs)}


def yes_subtree_leaves(tr, qname):
    """folhas que só se alcançam passando 'sim' na pergunta qname"""
    out = set()

    def rec(i, need):
        nd = tr.nodes[i]
        for ch, yes in ((nd.no, False), (nd.yes, True)):
            nq = nd.question == qname and yes
            if isinstance(ch, str):
                if need or nq:
                    out.add(H.Tree.leaf_index(ch))
            else:
                rec(ch, need or nq)
    # percorre a árvore inteira; uma folha "conta" se existe um caminho até ela que
    # exige qname==True nalgum nó
    def walk(i, req):
        nd = tr.nodes[i]
        for ch, yes in ((nd.no, False), (nd.yes, True)):
            r = req or (yes and nd.question == qname)
            if isinstance(ch, str):
                if r:
                    out.add(H.Tree.leaf_index(ch))
            else:
                walk(ch, r)
    if tr.leaf_only is None:
        walk(0, False)
    return out


print(f"{len(never)} perguntas nunca-verdadeiras\n")
tot = collections.Counter()
for name in ("MGC", "BAP", "DUR"):
    to, qo2 = T._trees(v, name)
    per = collections.Counter()
    for s, tr in enumerate(to):
        if tr.leaf_only is None:
            n_all = len(all_leaves(tr))
            for q in never:
                y = yes_subtree_leaves(tr, q)
                if y:
                    per[q] += len(y)
    print(f"== {name}")
    for q, c in per.most_common():
        print(f"   {q:<50} exige 'sim' em {c} folhas")
    print(f"   -- total (soma sobre estados): {sum(per.values())}")
    tot[name] = sum(per.values())
print("\ntotal por stream:", dict(tot))
