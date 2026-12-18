# -*- coding: utf-8 -*-
"""Gera o notebook do Kaggle para treinar voicebanks HTS (do zero ou finetune).

    python tools/make_kaggle_notebook.py

Regera sempre `kaggle_hts_training.ipynb` na raiz do repositório.
"""
from __future__ import annotations
import json
import os
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "kaggle_hts_training.ipynb")

C: list[tuple[str, str]] = []


def md(src):
    C.append(("markdown", textwrap.dedent(src).strip("\n")))


def code(src):
    C.append(("code", textwrap.dedent(src).strip("\n")))


# --------------------------------------------------------------------- 0
md(r"""
# Treinar um voicebank HTS para o CeVIO — do zero ou por fine-tuning

Pipeline completo, para correr na GPU do Kaggle sem instalar nada à mão:

```
dados (wav + partitura)  →  QC de limpeza  →  análise (WORLD)  →  treino / MAP
        →  validação (cobertura, pré-escuta)  →  transplant para a árvore do CeVIO  →  .tsvoice
```

**Modos**
| `MODE` | O que faz | Quando usar |
|---|---|---|
| `train` | treina do zero (HMM + árvores MDL) | voz nova, sem modelo base |
| `finetune` | adaptação MAP sobre um modelo existente, mantendo as árvores | poucos dados, quer timbre de um modelo já bom |

**O que torna a voz “limpa” no CeVIO** (tudo isto está no notebook):

1. **QC dos áudios** — clipping, offset DC, fundo de ruído, silêncio, loudness
   desigual e desalinhamento áudio↔partitura. Áudio sujo = voz suja, e nenhum
   algoritmo o conserta.
2. **Cobertura de folhas** — as folhas da árvore do CeVIO que os labels não
   alcançam recebem a média das vizinhas → espectro genérico, som “borrado”.
   Este notebook mede isso antes e depois (`check --leaves`).
3. **`transplant` em vez de colar o modelo dentro do .tsvoice** — mantém o
   ficheiro, o cabeçalho e as árvores do CeVIO e só troca médias/variâncias,
   recalibra o ganho `c0` nas vogais e nivela as consoantes.
4. **Durações, LF0 e VIB ficam os do CeVIO** por omissão (evita deriva de pitch
   em notas longas e mantém o timing natural do motor).

---

## Como preparar os dados

Uma pasta com **pares** `nome.wav` + `nome.json` (ou `nome.ust`) — a partitura
**cantada** naquele áudio, com as letras em hiragana/katakana (`あ`, `ー` =
nota ligada, `R` = pausa).

```json
{ "tempo": 110, "beat": "4/4", "key": 0,
  "notes": [ {"pitch":"C4","len":1,"lyric":"あ"}, {"pitch":"R","len":1,"lyric":"R"} ] }
```

* gravação mono, **48 kHz**, sem reverb e sem compressão agressiva;
* **≥ 30 min** de canto bem anotado para `train`; 5–10 min já servem para `finetune`;
* deixe ~0,3 s de silêncio **antes** da 1.ª nota e ~0,4 s depois da última.

Publique essa pasta como **dataset do Kaggle** e carregue-a na sessão
(*Add data* → *Your datasets*). O notebook encontra-a sozinho.

Também precisa de:

* **o devkit** (`vendor/tsdevkit`) — publique-o como dataset ou ponha o URL do git na `CONFIG`;
* **uma base `.tsvoice` do CeVIO** (ex.: `m603_normal_svss.tsvoice`) para o passo final de `transplant`;
* para `finetune`, um **modelo base `.htsvoice`**.
""")

# --------------------------------------------------------------------- 1
md(r"""
## 1 · Instalação
""")
code(r"""
import importlib.util, subprocess, sys, os

def _has(m):
    try:
        return importlib.util.find_spec(m) is not None
    except Exception:
        return False

MISSING = [m for m in ("numpy", "scipy", "soundfile") if not _has(m)]
if MISSING:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *MISSING])

if not _has("pyworld"):          # WORLD: harvest/cheaptrick/d4c – análise de qualidade
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "pyworld"])
    except Exception as e:
        print("pyworld não instalou:", e, "-> o devkit usa o analisador de reserva (pior)")

import numpy as np, scipy
print("python", sys.version.split()[0], "| numpy", np.__version__, "| scipy", scipy.__version__)
print("pyworld:", "sim" if _has("pyworld") else "NÃO  (instale para melhor análise)")
""")

# --------------------------------------------------------------------- 2
md(r"""
## 2 · Encontrar o devkit

Ordem de procura: variável `HTS_DEVKIT` → datasets carregados no Kaggle →
pasta de trabalho → repositório git (`DEVKIT_GIT`).
""")
code(r"""
import glob, os, sys, subprocess

DEVKIT_GIT = ""          # ex.: "https://github.com/<user>/Pip-Synthesizer_sc.git"  (vazio = não clonar)

def _vendor_dir():
    hits = []
    if os.environ.get("HTS_DEVKIT"):
        hits.append(os.path.join(os.environ["HTS_DEVKIT"], "tsdevkit", "train.py"))
    for root in ("/kaggle/input", "/kaggle/working", os.getcwd()):
        if os.path.isdir(root):
            hits += sorted(glob.glob(os.path.join(root, "**", "tsdevkit", "train.py"), recursive=True))
    for p in hits:
        d = os.path.dirname(p)                       # .../vendor/tsdevkit
        if os.path.isfile(os.path.join(d, "quality.py")) and os.path.isfile(os.path.join(d, "transplant.py")):
            return os.path.dirname(d)                # .../vendor
    return None

VENDOR = _vendor_dir()
if VENDOR is None and DEVKIT_GIT:
    dst = "/kaggle/working/_devkit"
    if not os.path.isdir(dst):
        subprocess.run(["git", "clone", "--depth", "1", DEVKIT_GIT, dst], check=True)
    VENDOR = os.path.join(dst, "vendor")

if VENDOR is None:
    raise SystemExit(
        "devkit não encontrado.\n"
        "  -> publique a pasta `vendor/` do repositório como dataset do Kaggle e carregue-a,\n"
        "     ou preencha DEVKIT_GIT acima, ou defina a variável de ambiente HTS_DEVKIT."
    )

if VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)

import tsdevkit
from tsdevkit import quality as Q
print("devkit:", VENDOR)
print("comandos:", ", ".join(["qc", "train", "finetune", "check", "synth", "transplant", "info"]))
""")

# --------------------------------------------------------------------- 3
md(r"""
## 3 · CONFIG — edita aqui
""")
code(r"""
import glob, os

# ------------------------- edita só esta bloco -------------------------
MODE        = "finetune"   # "train" (do zero)  |  "finetune" (MAP sobre modelo base)
NAME        = "minha_voz"  # nome do comentário do modelo

DATA        = ""           # pasta com pares nome.wav + nome.json   (vazio = descobrir)
BASE_VOICE  = ""           # só em finetune: .htsvoice/.tsvoice de partida   (vazio = descobrir)
CEVIO_BASE  = ""           # .tsvoice ORIGINAL do CeVIO (dá as árvores)      (vazio = descobrir)

OUT         = "/kaggle/working/voz_hts"
FS          = 48000        # sample rate do treino
CLEAN       = True         # True = grava versões limpas (mono, FS, sem DC) e treina nessas

# treino do zero
MDL         = 1.0          # maior = árvores menores/more robustas; menor = mais detalhe
ALIGN_ITERS = 6            # iterações de alinhamento Viterbi
MIN_OCC     = ["MGC=30", "LF0=15", "BAP=30"]   # ocorrência mínima por folha

# finetune
TAU         = 30.0         # maior = muda menos o modelo base (começa com 30–50)

# transplant para o CeVIO
PARTS       = "mgc,bap"    # mgc,bap  (dur/lf0 NÃO: podem desafinar/derivar)
CONSONANTS  = 0.7          # 0..1 – nível das consoantes face ao CeVIO
N_SCORES    = 6000         # partituras aleatórias para mapear as folhas (mais = melhor)
# -----------------------------------------------------------------------

os.makedirs(OUT, exist_ok=True)
INPUT_ROOTS = [r for r in ("/kaggle/input", "/kaggle/working") if os.path.isdir(r)]

def _glob(pat):
    out = []
    for r in INPUT_ROOTS:
        out += sorted(glob.glob(os.path.join(r, "**", pat), recursive=True))
    return out

def _find_data():
    for r in INPUT_ROOTS:
        for d, _, fs_ in os.walk(r):
            if any(f.endswith(".wav") for f in fs_) and any(f.endswith((".json", ".ust")) for f in fs_):
                return d
    return ""

def _is_cevio(p):
    try:
        from tsdevkit.cli import load_voice_any
        v, b = load_voice_any(p)
        return b[:16].find(b"HTS") >= 0 or p.lower().endswith(".tsvoice")
    except Exception:
        return False

if not DATA:
    DATA = _find_data()
if not BASE_VOICE:
    c = [p for p in _glob("*.htsvoice") + _glob("*.tsvoice")]
    BASE_VOICE = c[0] if c else ""
if not CEVIO_BASE:
    c = [p for p in _glob("*.tsvoice") if os.path.abspath(p) != os.path.abspath(BASE_VOICE or "")]
    c = [p for p in c if _is_cevio(p)] or c
    CEVIO_BASE = c[0] if c else ""

MODEL = os.path.join(OUT, f"{NAME}.htsvoice")
FINAL = os.path.join(OUT, f"{NAME}_cevio.tsvoice")

print(f"MODE        = {MODE}")
print(f"DATA        = {DATA or '*** NÃO ENCONTRADO ***'}")
print(f"BASE_VOICE  = {BASE_VOICE or '(não usado)'}")
print(f"CEVIO_BASE  = {CEVIO_BASE or '*** NÃO ENCONTRADO – sem transplant ***'}")
print(f"OUT         = {OUT}")
if MODE == "finetune" and not BASE_VOICE:
    raise SystemExit("finetune precisa de BASE_VOICE (modelo .htsvoice/.tsvoice de partida)")
if not DATA:
    raise SystemExit("DATA não encontrado – carregue o dataset com os pares wav+json")
""")

# --------------------------------------------------------------------- 4
md(r"""
## 4 · QC — o áudio tem de estar limpo

É o passo que mais determina a qualidade da voz final. Mede por ficheiro:

| métrica | problema que deteta |
|---|---|
| `clip_pct` | distorção de topo de escala (voz “cortada”) |
| `dc` | offset DC → desloca o ganho `c0` do MGC |
| `noise_dbfs` / `silence_pct` | fundo de ruído alto entra nas folhas de silêncio |
| `spread_db` | dinâmica plana = sem variação de volume |
| `dur_delta_pct` | áudio desalinhado com a partitura |
| `sr` / `channels` | reamostragem/mono feitas depois, com perda |
| `bad_lyrics` | letras que o fonematizador não entende |

**ERRO** = não treinar assim. **aviso** = degrada a voz.
""")
code(r"""
import pandas as pd
import matplotlib.pyplot as plt

rows = Q.run(DATA, target_fs=FS)
print("\n" + Q.summary(rows))

df = pd.DataFrame([{k: v for k, v in r.items() if not isinstance(v, (list, dict))} for r in rows])
df.to_csv(os.path.join(OUT, "qc_relatorio.csv"), index=False)

bad = [r for r in rows if r["n_err"]]
if bad:
    print(f"\n!! {len(bad)} ficheiro(s) com ERROS – ver 'qc_relatorio.csv' e corrija antes de treinar.")
else:
    print("\nsem erros – dados utilizáveis.")

cols = ["file", "dur_s", "peak_dbfs", "clip_pct", "dc", "silence_pct", "spread_db", "dur_delta_pct", "n_err", "n_warn"]
df[[c for c in cols if c in df.columns]].head(20)
""")

code(r"""
fig, ax = plt.subplots(1, 4, figsize=(16, 3.4))
ax[0].hist(df["peak_dbfs"].dropna(), bins=30); ax[0].set_title("pico (dBFS)"); ax[0].axvline(-1, color="r", ls="--")
ax[1].hist(df["clip_pct"].dropna().clip(0, 5), bins=30); ax[1].set_title("clipping (%)")
ax[2].hist(df["silence_pct"].dropna(), bins=30); ax[2].set_title("silêncio (%)")
ax[3].hist(df["dur_delta_pct"].dropna(), bins=30); ax[3].set_title("Δ áudio vs partitura (%)"); ax[3].axvline(0, color="g", ls="--")
plt.tight_layout(); plt.show()
""")

# --------------------------------------------------------------------- 5
md(r"""
## 5 · Limpeza (opcional)

Grava cópias em mono, no `FS`, sem offset DC e sem clipping.
**Não** corta silêncio nem normaliza por ficheiro — os tempos têm de bater com a
partitura e a loudness relativa entre frases é informação do cantor.
""")
code(r"""
if CLEAN:
    CLEAN_DIR = os.path.join(OUT, "dados_limpos")
    done = Q.clean(DATA, CLEAN_DIR, target_fs=FS)
    DATA_TRAIN = CLEAN_DIR
    print(f"{len(done)} ficheiro(s) limpos -> {CLEAN_DIR}")
else:
    DATA_TRAIN = DATA
    print("CLEAN=False -> a treinar diretamente sobre", DATA)
""")

# --------------------------------------------------------------------- 6
md(r"""
## 6 · Análise de amostra (features)

Confirma que a análise funciona, mostra a gama de F0 e o nº de quadros.
""")
code(r"""
from tsdevkit import features as F
from tsdevkit.quality import find_pairs

pairs = find_pairs(DATA_TRAIN)
print(f"{len(pairs)} pares wav+partitura\n")
for w, s in pairs[:6]:
    d = F.extract(w, fs=FS, frame_period=240, n_mgc=50, n_bap=22, alpha=0.55)
    f0 = d["f0"]; v = f0[f0 > 0]
    print(f"  {os.path.basename(w):<40} {len(f0):>6} quadros  "
          f"F0 {v.min() if len(v) else 0:6.1f}–{v.max() if len(v) else 0:6.1f} Hz  "
          f"voiced {100*len(v)/max(len(f0),1):4.1f}%  mgc {d['mgc'].shape}")
""")

# --------------------------------------------------------------------- 7
md(r"""
## 7 · Treino

`train` = do zero · `finetune` = MAP sobre o modelo base (mantém as árvores).
""")
code(r"""
import subprocess, sys, time

env = dict(os.environ)
env["PYTHONPATH"] = VENDOR + os.pathsep + env.get("PYTHONPATH", "")
env["PYTHONIOENCODING"] = "utf-8"

if MODE == "train":
    cmd = [sys.executable, "-m", "tsdevkit", "train", DATA_TRAIN,
           "-o", MODEL, "--name", NAME, "--mdl", str(MDL), "--align-iters", str(ALIGN_ITERS)]
    for mo in MIN_OCC:
        cmd += ["--min-occ", mo]
else:
    cmd = [sys.executable, "-m", "tsdevkit", "finetune", BASE_VOICE, DATA_TRAIN,
           "-o", MODEL, "--name", NAME, "--tau", str(TAU)]

print("$", " ".join(cmd), "\n")
t0 = time.time()
r = subprocess.run(cmd, env=env)
print(f"\n[{time.time()-t0:.0f}s] exit={r.returncode}")
assert r.returncode == 0, "treino falhou"
assert os.path.exists(MODEL), MODEL
""")

# --------------------------------------------------------------------- 8
md(r"""
## 8 · Validação

* `info` — estrutura do modelo;
* `check --leaves` — **cobertura de folhas**: é o número que diz quanto da árvore
  do CeVIO vai receber parâmetros reais em vez de médias borradas.
""")
code(r"""
def run(*args):
    env = dict(os.environ); env["PYTHONPATH"] = VENDOR; env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([sys.executable, "-m", "tsdevkit", *args], env=env).returncode

print("=== info ===");            run("info", MODEL)
print("\n=== check (perguntas + folhas) ==="); run("check", MODEL, "--songs", "400", "--leaves")
""")

# --------------------------------------------------------------------- 9
md(r"""
## 9 · Pré-escuta

O vocoder do devkit **não** é o motor do CeVIO — serve para ouvir se a voz está
com artefactos (roncos, cortes, ruído), não para julgar o timbre final.
""")
code(r"""
from IPython.display import Audio, display

test = {"tempo": 120, "beat": "4/4", "key": 0, "notes": [
    {"pitch": "C4", "len": 1, "lyric": "あ"}, {"pitch": "D4", "len": 1, "lyric": "い"},
    {"pitch": "E4", "len": 1, "lyric": "う"}, {"pitch": "G4", "len": 2, "lyric": "え"},
    {"pitch": "G4", "len": 1, "lyric": "ー"}, {"pitch": "R", "len": 1, "lyric": "R"},
    {"pitch": "A4", "len": 1, "lyric": "か"}, {"pitch": "G4", "len": 1, "lyric": "き"},
    {"pitch": "E4", "len": 2, "lyric": "く"}, {"pitch": "R", "len": 1, "lyric": "R"}]}
score_path = os.path.join(OUT, "preview.json")
import json; json.dump(test, open(score_path, "w"), ensure_ascii=False)

prev = os.path.join(OUT, "preview.wav")
if run("synth", MODEL, score_path, "-o", prev) == 0:
    print("pré-escuta do modelo treinado:")
    display(Audio(prev))
else:
    print("synth falhou")
""")

# --------------------------------------------------------------------- 10
md(r"""
## 10 · Transplant para o CeVIO

Coloca o modelo treinado **dentro das árvores do `.tsvoice` original do CeVIO**,
mantendo o ficheiro, o cabeçalho e as extensões do CeVIO e trocando só as
médias/variâncias das folhas, com:

* **ganho `c0` recalibrado** pela energia real das vogais (o volume fica como no CeVIO);
* **consoantes nivéis** (`CONSONANTS` 0..1) para não soarem “soltas”;
* **durações, LF0 e VIB os do CeVIO** (evita deriva de pitch em notas longas);
* **silêncio/pausa/respiração os do CeVIO** (a voz treinada tem ruído aí).
""")
code(r"""
if not CEVIO_BASE:
    raise SystemExit("sem CEVIO_BASE – salta esta célula e usa o .htsvoice diretamente no pip_synth")

cmd = [sys.executable, "-m", "tsdevkit", "transplant",
       CEVIO_BASE, MODEL, "-o", FINAL,
       "--parts", PARTS, "--consonants", str(CONSONANTS), "--scores", str(N_SCORES)]
print("$", " ".join(cmd), "\n")
r = subprocess.run(cmd, env={**os.environ, "PYTHONPATH": VENDOR, "PYTHONIOENCODING": "utf-8"})
assert r.returncode == 0 and os.path.exists(FINAL), "transplant falhou"
""")

# --------------------------------------------------------------------- 11
md(r"""
## 11 · Verificação final — “está limpo e funciona no CeVIO”

Compara a estrutura do ficheiro gerado com a base (tem de ser idêntica, senão o
CeVIO recusa ou escolhe folhas erradas) e mede a cobertura de folhas **da árvore
do CeVIO** com o gerador de labels.
""")
code(r"""
from tsdevkit.cli import load_voice_any
from tsdevkit.transplant import leaf_coverage
from tsdevkit import htsvoice as H

B, _ = load_voice_any(CEVIO_BASE)
O, _ = load_voice_any(FINAL)

ok = True
def chk(cond, msg):
    global ok
    ok &= bool(cond)
    print(("  OK   " if cond else "  FALHA") + "  " + msg)

print("estrutura:")
chk(O.nstate == B.nstate, f"estados {O.nstate} == {B.nstate}")
chk(O.fs == B.fs and abs(O.frame_period - B.frame_period) < 1e-9, f"fs {O.fs} / quadro {O.frame_period}")
chk(sorted(O.streams) == sorted(B.streams), f"streams {sorted(O.streams)}")
chk(len(O.duration_pdfs) == len(B.duration_pdfs), f"duração: {len(O.duration_pdfs)} folhas (inalterada)")
chk(len(O.duration_qs.qs) == len(B.duration_qs.qs), f"perguntas de duração {len(O.duration_qs.qs)}")
for n in B.streams:
    sb, so = B.streams[n], O.streams[n]
    chk([len(p) for p in so.pdfs] == [len(p) for p in sb.pdfs] and len(so.questions.qs) == len(sb.questions.qs),
        f"{n}: folhas {[len(p) for p in so.pdfs]} e {len(so.questions.qs)} perguntas == base")
chk(all(l.startswith(("HTS_SVSS", "[POSITION", "FULLCONTEXT")) or ":" in l
        for l in O.header_lines[:5]), "cabeçalho legível")

print("\ncobertura de folhas da árvore do CeVIO (quanto maior, mais limpa a voz):")
for name, (tc, tl, pct, per) in leaf_coverage(B, n_scores=N_SCORES).items():
    bar = "#" * int(pct / 5)
    print(f"   {name:<5} {tc:>5}/{tl:<5} {pct:5.1f}%  {bar}")
    print(f"         estado: " + " ".join(f"{a}/{b}" for a, b in per))

print("\nverdict:", "ESTRUTURA OK – pronto para o CeVIO" if ok else "HÁ PROBLEMAS – ver acima")
""")

# --------------------------------------------------------------------- 12
md(r"""
## 12 · Empacotar para download
""")
code(r"""
import zipfile
zip_path = os.path.join(OUT, f"{NAME}_para_cevio")
with zipfile.ZipFile(zip_path + ".zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in (FINAL, MODEL, os.path.join(OUT, "qc_relatorio.csv"), prev):
        if os.path.exists(p):
            z.write(p, os.path.basename(p))
print("downloads:")
for p in sorted(glob.glob(os.path.join(OUT, "*"))):
    print(f"  {os.path.getsize(p)/1024:9.1f} kB  {p}")
print("\nO ficheiro para o CeVIO é:", FINAL)
""")

# --------------------------------------------------------------------- 13
md(r"""
---

## Se a voz não ficou limpa

| sintoma | causa provável | remédio |
|---|---|---|
| rouído/chuva nas vogais | poucos dados ou ruído de fundo gravado | mais frases limpas; veja `silence_pct` e `noise_dbfs` no QC |
| voz “borrada”, sem definição | folhas da árvore do CeVIO sem dados | suba `N_SCORES`; veja a cobertura do passo 11 (MGC é o stream mais exigente) |
| consoantes fracas/soltas | nível das consoantes abaixo do CeVIO | suba `CONSONANTS` para 0.85–1.0 e refaça o passo 10 |
| volume diferente do original | ganho `c0` mal calibrado | o `transplant` calibra sozinho; se falhar, use `--c0-offset` manual |
| deriva de pitch em notas longas | `dur` transplantado | use `PARTS = "mgc,bap"` (por omissão) |
| cliques/estalidos | clipping ou fronteiras de nota erradas | `clip_pct > 0` no QC; refaça o alinhamento com `ALIGN_ITERS = 10` |
| CeVIO recusa o ficheiro | modelo colado sem passar pelo `transplant` | use sempre o `transplant` (passo 10) |
| timbre “de outra pessoa” no finetune | `TAU` baixo demais | suba `TAU` (50–100) para mexer menos no modelo base |

**Regras de ouro para a voz limpa**

1. 48 kHz mono, sem reverb, sem compressão, sem clipping — **QC primeiro**.
2. ≥ 30 min para `train`; ≥ 5 min bem anotados para `finetune`.
3. Nunca colar o `.htsvoice` treinado dentro do `.tsvoice` do CeVIO — sempre `transplant`.
4. Manter `mgc,bap` (não `dur`, não `lf0`).
5. Ouvir sempre a pré-escuta **e** testar no CeVIO antes de publicar.
""")


def build():
    cells = []
    for i, (kind, src) in enumerate(C):
        if kind == "markdown":
            cells.append({"cell_type": "markdown", "id": f"md{i:02d}", "metadata": {},
                          "source": src.splitlines(keepends=True)})
        else:
            cells.append({"cell_type": "code", "id": f"code{i:02d}", "execution_count": None,
                          "metadata": {}, "outputs": [], "source": src.splitlines(keepends=True)})
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.10"},
            "title": "Treino de voicebank HTS para o CeVIO",
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


if __name__ == "__main__":
    nb = build()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(nb, f, ensure_ascii=False, indent=1)
    n_code = sum(1 for k, _ in C if k == "code")
    print(f"{OUT}  ({len(C)} células: {n_code} código, {len(C) - n_code} markdown)")
