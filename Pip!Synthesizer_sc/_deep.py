# -*- coding: utf-8 -*-
"""Diagnóstico exato das folhas inalcançáveis: que condição do caminho as bloqueia."""
import sys, re, collections
import numpy as np
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import all_leaves, BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T
from tsdevkit.htsvoice import Tree

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
v, _ = load_voice_any(BASE)
labs = T.random_labels(N)
print(f"{len(labs)} labels")


def matrix(qset, labs, names):
    ix = {n: i for i, n in enumerate(names)}
    M = np.zeros((len(labs), len(names)), bool)
    for j, n in enumerate(names):
        alts = [x for p in qset.qs[n] for x in p.split(",") if x]
        pat = "|".join("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in a)
                       for a in alts)
        rx = re.compile("(?:" + pat + ")\\Z", re.S)
        M[:, j] = [bool(rx.match(l)) for l in labs]
    return M, ix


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


for name in ("MGC", "BAP", "DUR"):
    to, qset = T._trees(v, name)
    used = set()
    for tr in to:
        if tr.leaf_only is None:
            used |= {nd.question for nd in tr.nodes.values()}
    names = sorted(used)
    M, ix = matrix(qset, labs, names)
    print(f"\n===== {name}  ({len(names)} perguntas, {M.shape[0]} labels)")

    unc = []
    for s, tr in enumerate(to):
        if tr.leaf_only is not None:
            continue
        L = all_leaves(tr)
        # travessia vectorizada
        reached = np.zeros(len(labs), np.int32)
        for li in range(len(labs)):
            j = 0
            while True:
                nd = tr.nodes[j]
                j = nd.yes if M[li, ix[nd.question]] else nd.no
                if isinstance(j, str):
                    reached[li] = Tree.leaf_index(j); break
        R = set(reached.tolist())
        for leaf in sorted(L - R):
            unc.append((s, tr, leaf))

    blocked = collections.Counter()
    detail = collections.defaultdict(list)
    for s, tr, leaf in unc:
        pq = path_questions(tr, leaf)
        cols = [(ix[q], yes) for q, yes in pq]

        def cnt(skip=-1):
            ok = np.ones(len(labs), bool)
            for k, (c, yes) in enumerate(cols):
                if k == skip:
                    continue
                ok &= M[:, c] if yes else ~M[:, c]
            return int(ok.sum())
        base = cnt()
        best, bi, bv = base, -1, 0
        for k in range(len(cols)):
            c2 = cnt(k)
            if c2 > bv:
                bv, bi, best = c2, k, c2
        q, yes = pq[bi] if bi >= 0 else ("?", None)
        blocked[(q, yes)] += 1
        detail[(q, yes)].append((s, leaf, base, bv, len(cols)))
    print(f"  folhas não alcançadas: {len(unc)}")
    for k, c in blocked.most_common(12):
        q, yes = k
        ex = detail[k][:2]
        print(f"    {c:>3} folhas  desbloqueadas por remover {q!r} (ramo {'sim' if yes else 'não'}) "
              f"-> {ex[0][2]} -> {ex[0][3]} labels")
        print(f"         padrões: {qset.qs.get(q, ['?'])[:3]}")
