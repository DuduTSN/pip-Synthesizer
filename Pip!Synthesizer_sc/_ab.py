# -*- coding: utf-8 -*-
"""Cobertura de folhas de um voicebank.  Uso: _ab.py <voz> [n] [--old-head]

--old-head  usa a versão antiga do 1.º carácter do label (flag de vozeio v/x)
            para poder medir o efeito de `labels.phone_class`.
"""
import sys, time, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit.cli import load_voice_any
from tsdevkit import transplant as T, labels as L
from tsdevkit.htsvoice import Tree

if "--old-head" in sys.argv:
    sys.argv.remove("--old-head")
    L.phone_class = lambda ph: "v" if ph not in L.VOICELESS else "x"


def all_leaves(tr):
    if tr.leaf_only is not None:
        return {Tree.leaf_index(tr.leaf_only)}
    out = set()
    for nd in tr.nodes.values():
        for ch in (nd.no, nd.yes):
            if isinstance(ch, str):
                out.add(Tree.leaf_index(ch))
    return out


VOICE = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 3000

v, _ = load_voice_any(VOICE)
labs = T.random_labels(N)
print(f"{os.path.basename(VOICE)}  {len(labs)} labels")
for name in ("MGC", "BAP", "DUR", "LF0"):
    try:
        to, qset = T._trees(v, name)
    except Exception:
        continue
    fo = T._FastQ(qset)
    tc = tl = 0
    t0 = time.time()
    for tr in to:
        if tr.leaf_only is not None:
            tl += 1; tc += 1; continue
        Lf = all_leaves(tr)
        R = {T._leaf(tr, fo, i, l) for i, l in enumerate(labs)}
        tc += len(R & Lf); tl += len(Lf)
    print(f"   {name}: {tc}/{tl} ({100*tc/tl:.1f}%)   [{time.time()-t0:.0f}s]")
    sys.stdout.flush()
