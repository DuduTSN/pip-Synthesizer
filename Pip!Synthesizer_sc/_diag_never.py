# -*- coding: utf-8 -*-
"""Agrupa as perguntas nunca verdadeiras do voice CeVIO por campo do label."""
import sys, random, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit.cli import load_voice_any
from tsdevkit import score as S, labels as L, htsvoice as H

v, _ = load_voice_any(r'C:\Users\35196\Desktop\ceviomodels\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice')
rnd = random.Random(1)
kana = [k for k in S.KANA if k not in "をゐゑっ"]
labs = []
for _ in range(40):
    sc = S.Score(rnd.choice([80, 100, 120, 150]), rnd.choice([(4, 4), (3, 4), (2, 4)]), rnd.randrange(12))
    p = rnd.randrange(52, 72)
    for ph in range(rnd.randrange(2, 5)):
        for n in range(rnd.randrange(2, 10)):
            p = max(48, min(84, p + rnd.choice([-5, -2, -1, 0, 1, 2, 3, 5])))
            sc.notes.append(S.Note(p, rnd.choice([0.5, 1, 1, 2, 3]), "ー" if rnd.random() < 0.1 else rnd.choice(kana)))
        sc.notes.append(S.Note(None, rnd.choice([0.5, 1]), "R"))
    labs += [x[1] for x in L.score_to_labels(sc)[1]]

qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)
qo = H.QuestionSet(qs)
never = [n for n in qs if not any(qo.match(n, l) for l in labs)]
print(f"{len(qs)} perguntas; {len(never)} nunca verdadeiras\n")

# agrupa pelo prefixo de nome (categoria CeVIO)
grp = collections.defaultdict(list)
for n in never:
    cat = n.split("_")[0] + "_" + n.split("_")[1] if n.count("_") >= 1 else n
    grp[cat].append(n)
for c in sorted(grp, key=lambda k: -len(grp[k])):
    print(f"== {c}  ({len(grp[c])})")
    for n in sorted(grp[c])[:40]:
        print("   ", n, "=>", qs[n])
