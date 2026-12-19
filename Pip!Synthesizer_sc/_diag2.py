# -*- coding: utf-8 -*-
"""Diagnóstico rápido de cobertura (saída imediata).

  python _diag2.py <voz.tsvoice> [n_scores] [max_labels]

[1] perguntas nunca verdadeiras  -> varrimento com saída antecipada (todos os labels)
[2] folhas alcançadas por stream -> travessia das árvores por label (só avalia as
    perguntas do caminho) + colunas só para os caminhos das folhas por preencher.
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
MAXL = int(sys.argv[3]) if len(sys.argv) > 3 else 120000
t0 = time.time()

v, _ = load_voice_any(VOICE)
labs = T.random_labels(N)
print(f"{os.path.basename(VOICE)}  {len(labs)} labels  [{time.time()-t0:.0f}s]", flush=True)

qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)
qo = H.QuestionSet(qs)

# ---------------------------------------------------------------- [1]
never = set(qs)
for l in labs:
    if not never:
        break
    for n in list(never):
        if qo.match(n, l):
            never.discard(n)
print(f"[1] perguntas: {len(qs)}; nunca verdadeiras: {len(never)} "
      f"({100 * (1 - len(never) / len(qs)):.1f}% alcançáveis)  [{time.time()-t0:.0f}s]", flush=True)
for x in sorted(never):
    print("      ", x, "=>", qs[x][:4], flush=True)

sub = labs[::max(1, len(labs) // MAXL)][:MAXL]        # só para o bloqueio
trav = labs                                            # cobertura: todos os labels


def mk(pats):
    """(literais, regexes): '*X*' sem '?' -> substring (muito mais rápido que regex)."""
    lits, rxs = [], []
    for p in pats:
        for a in p.split(","):
            if not a:
                continue
            if a.startswith("*") and a.endswith("*") and len(a) > 2 \
               and "*" not in a[1:-1] and "?" not in a:
                lits.append(a[1:-1])
            else:
                rxs.append(re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c)
                                              for c in a), re.S))
    return lits, rxs


def col(pats, labels):
    lits, rxs = mk(pats)
    out = np.zeros(len(labels), bool)
    for i, l in enumerate(labels):
        hit = False
        for x in lits:
            if x in l:
                hit = True
                break
        if not hit:
            for r in rxs:
                if r.fullmatch(l):
                    hit = True
                    break
        out[i] = hit
    return out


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


print(f"\n[2] subamostra: {len(sub)} labels  [{time.time()-t0:.0f}s]", flush=True)
print("[2] folhas inalcançáveis e bloqueio", flush=True)
for name in ("MGC", "BAP", "DUR", "LF0"):
    try:
        to, qset = T._trees(v, name)
    except Exception:
        continue
    # compila as perguntas usadas (nome -> matcher)
    M = {}
    for tr in to:
        if tr.leaf_only is None:
            for nd in tr.nodes.values():
                M.setdefault(nd.question, mk(qset.qs[nd.question]))

    def hit(q, l):
        lits, rxs = M[q]
        for x in lits:
            if x in l:
                return True
        for r in rxs:
            if r.fullmatch(l):
                return True
        return False

    unc = []          # (estado, árvore, folha) por preencher
    tc = tl = 0
    R = [set() for _ in to]        # folhas alcançadas por estado
    memo = {}                       # pergunta -> bool, reutilizado dentro do mesmo label
    for l in trav:
        memo.clear()
        for s, tr in enumerate(to):
            if tr.leaf_only is not None:
                continue
            i = 0
            while True:
                nd = tr.nodes[i]
                q = nd.question
                m = memo.get(q)
                if m is None:
                    m = memo[q] = hit(q, l)
                i = nd.yes if m else nd.no
                if isinstance(i, str):
                    R[s].add(Tree.leaf_index(i)); break
    for s, tr in enumerate(to):
        if tr.leaf_only is not None:
            tl += 1; tc += 1; continue
        Lf = all_leaves(tr)
        tc += len(R[s] & Lf); tl += len(Lf)
        for leaf in sorted(Lf - R[s]):
            unc.append((s, tr, leaf))
    print(f"  {name}: {tc}/{tl} ({100*tc/max(tl,1):.1f}%)  –  {len(unc)} folhas inalcançáveis  [{time.time()-t0:.0f}s]", flush=True)

    if unc:
        # colunas só para as perguntas dos caminhos das folhas por preencher
        need = {}
        paths = []
        for s, tr, leaf in unc:
            pq = path_questions(tr, leaf)
            paths.append((s, tr, pq))
            for q, _ in pq:
                need.setdefault(q, None)
        for q in need:
            need[q] = col(qset.qs[q], sub)
        blocked = collections.Counter()
        for s, tr, pq in paths:
            if not pq:
                continue
            cols = [(need[q], yes) for q, yes in pq]
            def cnt(skip=-1):
                ok = np.ones(len(sub), bool)
                for k, (c, yes) in enumerate(cols):
                    if k == skip:
                        continue
                    ok &= c if yes else ~c
                return int(ok.sum())
            bv, bi = cnt(), -1
            for k in range(len(cols)):
                c2 = cnt(k)
                if c2 > bv:
                    bv, bi = c2, k
            if bi >= 0:
                blocked[pq[bi]] += 1
        for (q, yes), c in blocked.most_common(6):
            print(f"      {c:>3} folhas  desbloqueadas por {q!r} (ramo {'sim' if yes else 'não'})"
                  f"  => {qset.qs.get(q, ['?'])[:3]}", flush=True)
print(f"\nTOTAL {time.time()-t0:.0f}s", flush=True)
