# -*- coding: utf-8 -*-
"""Label completo: onde fica o campo @NN final que os padrões *@N testam?"""
import sys, os, re
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import transplant as T

labs = T.random_labels(4, seed=3)
for l in labs[:2]:
    print(l)
    print()

# onde ocorre '@' em cada label e que dela seguem
for l in labs[:200]:
    hits = re.findall(r".{6}@.{6}", l)
    break
print("contextos de @ (1.label):", hits[:10])

# todos os contextos à volta de @ numa amostra
ctx = set()
for l in labs[:2000]:
    for m in re.finditer(r".{0,8}@.{0,8}", l):
        ctx.add(m.group(0))
for c in sorted(ctx)[:40]:
    print(repr(c))
