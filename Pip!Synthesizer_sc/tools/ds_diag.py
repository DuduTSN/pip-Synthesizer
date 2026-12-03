"""Diagnóstico das consoantes do DiffSinger: renderiza a mesma frase em várias variantes, mede quanto
tempo o ruído de consoante se prolonga para dentro da vogal e grava um WAV de cada variante.

Uso:  python tools/ds_diag.py "pasta_do_voicebank_diffsinger" [pasta_de_saida]
Ouça os WAV e/ou veja a tabela: a variante com «ruído na vogal» mais baixo é a que prolonga menos.
Depois diga-me qual variante soa certa (ou cole aqui a tabela e o cabeçalho do relatório)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np  # noqa: E402
from scipy.io import wavfile  # noqa: E402
from scipy.signal import butter, sosfilt  # noqa: E402

from core import diffsinger as ds  # noqa: E402
from core.engine import merged  # noqa: E402
from core.project import Note  # noqa: E402
from core.synth import SR  # noqa: E402

TEMPO = 82.0
LYRICS = ["ちゅ", "う", "つ", "た", "し", "さ", "ふ", "か", "ちゅ", "た"]      # sílabas com consoantes de ruído e oclusivas
VARIANTS = [
    ("base", {}),
    ("sem_variancia", {"ds_variance": False}),
    ("mel_e", {"ds_mel_base": "e"}),
    ("mel_10", {"ds_mel_base": "10"}),
    ("sem_variancia_mel_e", {"ds_variance": False, "ds_mel_base": "e"}),
    ("sem_variancia_mel_10", {"ds_variance": False, "ds_mel_base": "10"}),
]


def noise_in_vowel(y, onsets):
    """Média, sobre as notas, de (energia > 4 kHz nos 50–200 ms depois do início da vogal) ÷ (pico dessa banda
    nos 100 ms antes): perto de 0 = a consoante acaba quando a vogal começa; perto de 1 = o ruído continua."""
    sos = butter(4, 4000.0, btype="high", fs=SR, output="sos")
    hf = np.abs(sosfilt(sos, y))
    k = int(0.01 * SR)
    env = np.convolve(hf, np.ones(k) / k, mode="same")
    out = []
    for t in onsets:
        a, b, c = int((t - 0.1) * SR), int(t * SR + 0.02 * SR), int(t * SR)
        pre = env[max(a, 0):b]
        post = env[c + int(0.05 * SR):c + int(0.2 * SR)]
        if len(pre) and len(post) and pre.max() > 1e-5:
            out.append(float(post.mean() / pre.max()))
    return float(np.mean(out)) if out else float("nan")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    root = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else "ds_diag_out"
    os.makedirs(outdir, exist_ok=True)
    bank = ds.DiffSingerBank(root)
    print(f"voicebank: {bank.name} | sr={bank.sr} hop={bank.hop} | vocoder={bank.voc_dir} voc_ln={bank.voc_ln}")
    print(f"dsconfig mel_base={bank.cfg.get('mel_base')!r} | línguas={list(bank.languages)} | lang={bank.lang}")
    spb = 60.0 / TEMPO
    notes = [Note(i * 1.0, 0.9, 62, ly) for i, ly in enumerate(LYRICS)]
    onsets = [n.start * spb for n in notes]
    missing = set()
    print(f"\n{'variante':<24}{'ruído na vogal':>16}   ficheiro")
    for name, over in VARIANTS:
        opts = merged(dict({"use_cache": False}, **over))
        try:
            y, missing = ds.render_notes(bank, notes, TEMPO, opts)
        except Exception as e:  # noqa: BLE001
            print(f"{name:<24}{'ERRO':>16}   {type(e).__name__}: {e}")
            continue
        y = np.asarray(y, dtype=np.float64)
        fp = os.path.join(outdir, f"{name}.wav")
        wavfile.write(fp, SR, (y / max(np.abs(y).max(), 1e-9) * 0.9 * 32767).astype(np.int16))
        print(f"{name:<24}{noise_in_vowel(y, onsets):>16.2f}   {fp}")
    if missing:
        print("\nletras sem fonemas neste modelo:", ", ".join(sorted(missing)))
    print("\nPlano de fonemas da primeira frase (símbolo, duração em ms):")
    plans, _ = ds.plan_phrases(bank, notes, TEMPO, merged({}))
    if plans:
        p = plans[0]
        inv = {v: k for k, v in bank.ids.items()}
        ft = bank.hop / bank.sr
        print("  " + "  ".join(f"{inv.get(t, t)}:{d * ft * 1000:.0f}" for t, d in zip(p["toks"], p["durs"])))


if __name__ == "__main__":
    main()
