# -*- coding: utf-8 -*-
"""Diagnóstico de cobertura de um voicebank.

  python _diag.py <voz.tsvoice|voz.htsvoice> [n_scores]

Lista (1) perguntas nunca verdadeiras e (2) para cada folha inalcançável, a
pergunta do caminho cuja remoção mais a desbloqueia.
"""
import sys, os, re, time, collections
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T, htsvoice as H
from tsdevkit.htsvoice import Tree

VOICE = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 3000

v, _ = load_voice_any(VOICE)
labs = T.random_labels(N)
print(f"{os.path.basename(VOICE)}  {len(labs)} labels\n")

qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)
qo = H.QuestionSet(qs)
never = [x for x in qs if not any(qo.match(x, l) for l in labs)]
print(f"[1] perguntas: {len(qs)}; nunca verdadeiras: {len(never)} "
      f"({100 * (1 - len(never) / len(qs)):.1f}% alcançáveis)")
for x in sorted(never):
    print("      ", x, "=>", qs[x][:4])
print()


def all_leaves(tr):
    if tr.leaf_only is not None:
        return {Tree.leaf_index(tr.leaf_only)}
    out = set()
    for nd in tr.nodes.values():
        for ch in (nd.no, nd.yes):
            if isinstance(ch, str):
                out.add(Tree.leaf_index(ch))
    return out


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
    if tr.leaf_only is None:
        walk(0, [])
    return found[0] if found else []


print("[2] folhas inalcançáveis e bloqueio")
for name in ("MGC", "BAP", "DUR", "LF0"):
    try:
        to, qset = T._trees(v, name)
    except Exception:
        continue
    fo = T._FastQ(qset)
    used = set()
    for tr in to:
        if tr.leaf_only is None:
            used |= {nd.question for nd in tr.nodes.values()}
    names = sorted(used)
    ix = {n: i for i, n in enumerate(names)}
    M = np.zeros((len(labs), len(names)), bool)
    for j, n in enumerate(names):
        alts = [x for p in qset.qs[n] for x in p.split(",") if x]
        pat = "|".join("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in a)
                       for a in alts)
        rx = re.compile("(?:" + pat + ")\\Z", re.S)
        M[:, j] = [bool(rx.match(l)) for l in labs]

    unc = []
    tc = tl = 0
    for s, tr in enumerate(to):
        if tr.leaf_only is not None:
            tl += 1; tc += 1; continue
        Lf = all_leaves(tr)
        R = set()
        for li in range(len(labs)):
            j = 0
            while True:
                nd = tr.nodes[j]
                j = nd.yes if M[li, ix[nd.question]] else nd.no
                if isinstance(j, str):
                    R.add(Tree.leaf_index(j)); break
        tc += len(R & Lf); tl += len(Lf)
        for leaf in sorted(Lf - R):
            unc.append((s, tr, leaf))

    blocked = collections.Counter()
    for s, tr, leaf in unc:
        pq = path_questions(tr, leaf)
        if not pq:
            continue
        cols = [(ix[q], yes) for q, yes in pq]
        def cnt(skip=-1):
            ok = np.ones(len(labs), bool)
            for k, (c, yes) in enumerate(cols):
                if k == skip:
                    continue
                ok &= M[:, c] if yes else ~M[:, c]
            return int(ok.sum())
        bv, bi = cnt(), -1
        for k in range(len(cols)):
            c2 = cnt(k)
            if c2 > bv:
                bv, bi = c2, k
        if bi >= 0:
            blocked[(pq[bi][0], pq[bi][1])] += 1
    print(f"  {name}: {tc}/{tl} ({100*tc/tl:.1f}%)  –  {len(unc)} folhas por estado")
    for (q, yes), c in blocked.most_common(6):
        print(f"      {c:>3} folhas  desbloqueadas por {q!r} (ramo {'sim' if yes else 'não'})"
              f"  => {qset.qs.get(q, ['?'])[:3]}")
    sys.stdout.flush()
