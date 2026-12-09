"""Verifica o catálogo de inglês: textos sem tradução, chaves sem uso e marcadores {x} inconsistentes.

    python tools/check_i18n.py
"""
import ast
import glob
import os
import string
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from core.i18n_en import EN  # noqa: E402
from core import world_engine  # noqa: E402,F401  (regista os motores WORLD)
from core.phonemizers import PHONEMIZERS  # noqa: E402
from core.resamplers import RESAMPLERS  # noqa: E402
from ext_pack_tool import TYPE_HINTS, TYPE_LABELS  # noqa: E402  (rótulos por variável)

# textos que passam por tr(variavel) e por isso não aparecem como tr("literal")
DYNAMIC = {"Início", "Projetos", "Cantores", "Definições", "Novo projeto", "Abrir projeto…",
           "Gerir cantores", "Novo", "Procurar…", "Abrir selecionado", "Remover da lista",
           "Azul", "Verde", "Claro", "Sakura", "Ciano", "Clássico (cinza + laranja)",
           "Pincel", "Selecionar", "Borracha", "Borracha (E): clique ou arraste para apagar notas",
           "Pincel (B): criar e esticar notas",
           "Selecionar (V): clicar ou arrastar uma área",
           "Rápido (YIN do programa + StoneMask)", "DIO + StoneMask", "Harvest (mais preciso, mais lento)",
           "Voz", "Tema", "Som", "Phonemizer"}
DYNAMIC |= set(TYPE_HINTS.values()) | set(TYPE_LABELS.values())
for group in (PHONEMIZERS, RESAMPLERS):
    for c in group.values():
        DYNAMIC |= {c.name, c.description}
        if getattr(c, "unavailable_hint", ""):
            DYNAMIC.add(c.unavailable_hint)

used = set()
for f in sorted(glob.glob("ui/*.py") + glob.glob("core/*.py")
                + ["main.py", "ext_pack_tool.py"]):
    tree = ast.parse(open(f, encoding="utf-8").read())
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "id", None) in ("tr", "tr_in"):
            args = n.args[1:] if n.func.id == "tr_in" else n.args
            if args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str):
                used.add(args[0].value)

need = used | DYNAMIC
missing = sorted(need - set(EN))
unused = sorted(set(EN) - need)
bad = []
for k, v in EN.items():
    a = {x[1] for x in string.Formatter().parse(k) if x[1]}
    b = {x[1] for x in string.Formatter().parse(v) if x[1]}
    if a != b:
        bad.append((k, a, b))

print(f"{len(EN)} traduções; {len(need)} textos usados")
print("sem tradução:", missing or "nenhum")
print("sem uso:", unused or "nenhum")
print("marcadores diferentes:", bad or "nenhum")
sys.exit(1 if (missing or bad) else 0)
