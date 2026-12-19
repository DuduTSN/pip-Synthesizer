# -*- coding: utf-8 -*-
"""Imprime as perguntas-chave do CeVIO com as respetivas listas de padrões."""
import re, sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import tsformat as T

VOICE = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\35196\Desktop\ceviomodels\m603_normal_svss.tsvoice"
NAMES = sys.argv[2:] or [
    "C-Phone_Boin", "C-Phone_Yuusei_Sema_Boin_or_N", "C-Phone_N",
    "C-Phone_u_or_N", "C-Phone_Boin_U_or_N", "C-Phone_OK",
    "C-Phone_Natural", "C-Phone_Option1", "C-Phone_Language_Independent_Vowel",
    "C-Phone_Language_Independent_Consonant",
]

data = open(VOICE, "rb").read()
txt = T.tsvoice_to_htsvoice(data).decode("utf-8", "replace")
qs = {}
for m in re.finditer(r"^QS\s+(\S+)\s+\{([^}]*)\}", txt, re.M):
    qs[m.group(1)] = re.findall(r'"([^"]*)"', m.group(2))

for n in NAMES:
    if n in qs:
        print(f"{n} ({len(qs[n])} padroes) => {qs[n]}")
    else:
        print(f"{n} AUSENTE")
print()
print("todas as C-Phone_*:")
for n in sorted(x for x in qs if x.startswith("C-Phone_")):
    print(f"  {n} => {qs[n][:8]}")
