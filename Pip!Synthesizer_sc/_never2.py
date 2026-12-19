# -*- coding: utf-8 -*-
"""Perguntas nunca verdadeiras com o novo `transplant.random_labels`."""
import sys, re, collections
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc')
from _cov import BASE
from tsdevkit.cli import load_voice_any
from tsdevkit import htsvoice as H
from tsdevkit import transplant as T

n = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
labs = T.random_labels(n)
v, _ = load_voice_any(BASE)
qs = {}
qs.update(v.duration_qs.qs)
for s in v.streams.values():
    qs.update(s.questions.qs)
qo = H.QuestionSet(qs)
never = [x for x in qs if not any(qo.match(x, l) for l in labs)]
print(f"{len(labs)} labels -> {len(never)}/{len(qs)} nunca verdadeiras "
      f"({100*(1-len(never)/len(qs)):.1f}% alcançáveis)\n")
for x in sorted(never):
    print("  ", x, "=>", qs[x])

c = collections.Counter(m.group(1) for l in labs
                        if (m := re.search(r"\^([0-9A-F]{2})_[0-9A-F]{2}~[0-9A-F]{2}-", l)))
print("\nCopt na sonda:", dict(sorted(c.items())))
