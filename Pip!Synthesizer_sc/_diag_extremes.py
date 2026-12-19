# -*- coding: utf-8 -*-
"""Separa causas: (a) valores fora do intervalo do gerador, (b) estrutura impossível."""
import sys, random, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit.cli import load_voice_any
from tsdevkit import score as S, labels as L, htsvoice as H

v, _ = load_voice_any(r'C:\Users\35196\Desktop\ceviomodels\vozes_cevio_testadas\dudu_A_timbre_MGC.tsvoice')
qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)
qo = H.QuestionSet(qs)

def gen(tempo, pitches, beats, kana, dyns, lens, n=40, seed=1):
    rnd = random.Random(seed)
    labs = []
    for _ in range(n):
        sc = S.Score(tempo, beats, rnd.randrange(12))
        p = rnd.choice(pitches)
        for ph in range(rnd.randrange(2, 5)):
            for k in range(rnd.randrange(2, 10)):
                p = max(min(pitches), min(max(pitches), p + rnd.choice([-5, -2, -1, 0, 1, 2, 3, 5])))
                sc.notes.append(S.Note(p, rnd.choice(lens), "ー" if rnd.random() < 0.1 else rnd.choice(kana)))
                if dyns:
                    sc.notes[-1].dynamic = rnd.choice(dyns)
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1]), "R"))
        labs += [x[1] for x in L.score_to_labels(sc)[1]]
    return labs

base_kana = [k for k in S.KANA if k not in "をゐゑっ"]
print("KANA:", "".join(S.KANA))
print("Note dyn field:", S.Note(60, 1, "あ").__dict__ if hasattr(S.Note(60,1,"あ"), "__dict__") else S.Note(60,1,"あ"))

# 1) baseline (igual ao cmd_check)
L1 = gen(100, list(range(52, 85)), (4,4), base_kana, None, [0.5,1,1,2,3])
# 2) extremos: tempo lento, graves, compassos variados, dinamicas, notas curtas
L2 = gen(45, list(range(36, 90)), (6,8), base_kana, ["n","c","d","mp","p","pp"], [0.041666, 0.0833, 0.125, 0.25, 0.5, 1, 2, 4], n=60, seed=7)

for tag, labs in (("baseline", L1), ("extremos", L2)):
    never = [n for n in qs if not any(qo.match(n, l) for l in labs)]
    print(f"\n{tag}: {len(labs)} labels, {len(never)}/{len(qs)} nunca verdadeiras ({100*(1-len(never)/len(qs)):.1f}% alcançáveis)")
    if tag == "extremos":
        for n in sorted(never):
            print("   ", n, "=>", qs[n])

# 3) onde aparece ']NN;' num label real? (estrutura)
lab = L1[5]
print("\nlabel exemplo:\n", lab)
print("\nsubstrings ']digits;':", re.findall(r"\]\d+;", lab))
print("substrings ']digits#':", re.findall(r"\]\d+#", lab))
print("substrings ']digits~':", re.findall(r"\]\d+~", lab))
print("substrings '*~digits@':", re.findall(r"~\d+@", lab))
