# -*- coding: utf-8 -*-
"""Para cada pergunta nunca-verdadeira: folhas sob o ramo SIM vs NÃO nas árvores do CeVIO.

Se o ramo SIM tem folhas, o CeVIO conseguia activar a pergunta com os SEUS labels
-> o nosso label tem de emitir aquele campo/padrão.
"""
import re, sys, os, collections
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T, htsvoice as H
from tsdevkit import transplant as TT

v, _ = TT.load_voice_any(r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice") if hasattr(TT, "load_voice_any") else (None, None)
if v is None:
    from tsdevkit.cli import load_voice_any
    v, _ = load_voice_any(r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice")

# perguntas nunca-verdadeiras (medidas pelo _diag) + as do /E
NEVER = ["C-Note_Bw-Pos-in_Decre_Percent<=100", "C-Note_Next_Acc_96th<=35",
         "C-Note_Next_Stac_96th<=60", "C-Note_Next_Stac_96th<=99",
         "C-Phone_Boin_or_N_with_both_OK_and_Option1", "L-Phone_Option1",
         "L-Phone_NG", "LL-Phone_NG", "R-Phone_NG", "RR-Phone_NG"]


def all_trees(v):
    for name, s in v.streams.items():
        for i, tr in enumerate(s.trees):
            yield f"{name}[{i}]", tr
    yield "DUR", v.duration_tree


def subtree_leaves(tr, fq, want_yes, q):
    """nº de folhas alcançáveis se a pergunta q for fixada a want_yes no seu primeiro uso."""
    # percorre: conta folhas sob o ramo onde q aparece com o valor dado
    tot = 0

    def walk(i, fixed):
        nd = tr.nodes[i]
        if nd.question == q:
            # segue só o ramo pedido
            ch = nd.yes if want_yes else nd.no
            if isinstance(ch, str):
                return 1
            return walk2(ch, None)
        for ch in (nd.yes, nd.no):
            if isinstance(ch, str):
                tot_local[0] += 0
            else:
                walk2(ch, None)
        return 0

    def walk2(i, _):
        nd = tr.nodes[i]
        for ch in (nd.yes, nd.no):
            if isinstance(ch, str):
                leaves[0] += 1
            else:
                walk2(ch, None)

    # simplificação: contar folhas de cada ramo do nó onde q aparece
    out = []
    for nd in tr.nodes.values():
        if nd.question == q:
            for tag, ch in (("sim", nd.yes), ("nao", nd.no)):
                n = [0]
                def cnt(i):
                    if isinstance(i, str):
                        n[0] += 1
                        return
                    d = tr.nodes[i]
                    cnt(d.yes); cnt(d.no)
                if isinstance(ch, str):
                    n[0] = 1
                else:
                    cnt(ch)
                out.append((tag, n[0]))
    return out


for q in NEVER:
    rows = []
    for tname, tr in all_trees(v):
        if tr.leaf_only is not None:
            continue
        if not any(nd.question == q for nd in tr.nodes.values()):
            continue
        rows.append((tname, subtree_leaves(tr, None, True, q)))
    if not rows:
        print(f"{q:<52} NÃO usada em nenhuma árvore")
        continue
    ys = sum(n for _, r in rows for t, n in r if t == "sim")
    ns = sum(n for _, r in rows for t, n in r if t == "nao")
    print(f"{q:<52} usada em {len(rows):2d} árvores   folhas sim={ys:<5d} nao={ns:<5d}")
    for tname, r in rows[:3]:
        print(f"      {tname:<14} {r}")
