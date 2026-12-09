"""Cria a pasta dos suplementos (`ext/`) ao lado do programa compilado.

O programa procura os suplementos em `<pasta do programa>/ext` (ao lado do `pip_synth.exe`),
por isso a build tem de garantir que essa pasta existe — e é aqui que se gera, com um
`LEIA-ME.txt` a explicar o que é.

    python tools/make_ext_folder.py                       # dist/pip_synth/ext
    python tools/make_ext_folder.py dist/pip_synth/ext     # destino à escolha
    python tools/make_ext_folder.py dist/pip_synth/ext ext # + copia os .pipsynth de «ext»

Os ficheiros que estiverem na pasta de origem (por omissão `ext/` na raiz do projeto) — os
`.pipsynth` e notas — são copiados para a pasta da build, para os suplementos de exemplo
virem já dentro do programa.
"""
from __future__ import annotations

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def make_ext_folder(dest: str, copy_from: str | None = None) -> tuple[str, list[str]]:
    """Cria `dest` (com LEIA-ME) e copia os .pipsynth de `copy_from`, se houverem."""
    from core.ext import README_TEXT

    os.makedirs(dest, exist_ok=True)
    note = os.path.join(dest, "LEIA-ME.txt")
    if not os.path.exists(note):
        with open(note, "w", encoding="utf-8") as f:
            f.write(README_TEXT)

    copied = []
    if copy_from and os.path.isdir(copy_from):
        for name in sorted(os.listdir(copy_from)):
            src = os.path.join(copy_from, name)
            if not os.path.isfile(src) or name == "LEIA-ME.txt":
                continue          # o LEIA-ME é gerado aqui, não se copia
            shutil.copy2(src, os.path.join(dest, name))
            copied.append(name)
    return dest, copied


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("-")]
    dest = args[0] if args else os.path.join(ROOT, "dist", "pip_synth", "ext")
    copy_from = args[1] if len(args) > 1 else os.path.join(ROOT, "ext")
    try:
        folder, copied = make_ext_folder(dest, copy_from)
    except Exception as e:  # noqa: BLE001
        print(f"[ERRO] pasta dos suplementos: {e}")
        return 1
    print(f"pasta dos suplementos: {folder}")
    if copied:
        print("  suplementos copiados: " + ", ".join(copied))
    else:
        print("  (sem .pipsynth para copiar — ponha-os em ext\\ e recompile)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
