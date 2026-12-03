"""Teste rápido do motor: sintetiza um voicebank de demonstração e confere o pitch da saída.
Uso: python tools/selftest.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402

import make_demo_voicebank  # noqa: E402
from core import world_engine  # noqa: E402
from core.engine import render_project  # noqa: E402
from core.project import Note, Project, Track  # noqa: E402
from core.synth import SR, Synthesizer, track_f0  # noqa: E402
from core.voicebank import DirSource, VoiceBank  # noqa: E402


def run_engine(bank, rid, notes):
    """Sintetiza `notes` com o resampler `rid` e confere o pitch medido de cada nota."""
    syn = Synthesizer(bank)
    p = Project(tempo=120)
    p.engine = {"resampler": rid}   # o padrão agora é o resampler externo
    p.tracks = [Track(singer_path="x", notes=[Note(*n) for n in notes])]
    audio, missing, _ = render_project(p, {"x": (bank, syn)})
    f0 = track_f0(audio[:, 0].astype(np.float64))
    ok = True
    print(f"[{rid}]")
    print(f"{'nota':>5}{'esperado':>10}{'medido':>10}")
    for st, ln, m, ly in notes:
        a, b = int((st * 0.5 + 0.2) / 0.005), int(((st + ln) * 0.5 - 0.05) / 0.005)
        seg = f0[a:b]
        seg = seg[seg > 0]
        got = float(np.median(seg)) if len(seg) else 0.0
        exp = 440 * 2 ** ((m - 69) / 12)
        good = abs(got / exp - 1) < 0.03
        ok &= good
        print(f"{ly:>5}{exp:>9.1f}Hz{got:>9.1f}Hz  {'OK' if good else 'FALHOU'}")
    print("Duração: %.1fs, pico %.2f" % (len(audio) / SR, np.abs(audio).max()))
    return ok and not np.isnan(audio).any()


def main():
    d = tempfile.mkdtemp(prefix="pip_selftest_")
    make_demo_voicebank.main(d)
    bank = VoiceBank(DirSource(d))
    notes = [(0, 2, 57, "a"), (2, 2, 60, "i"), (4, 3, 64, "u"), (7, 2, 67, "o")]
    ok = run_engine(bank, "psola_phrase", notes)
    if world_engine.available():   # o pyworld é opcional
        for rid in ("world_phrase", "world_note"):
            ok &= run_engine(bank, rid, notes)
    else:
        print("[world_*] pyworld não instalado: motores WORLD ignorados (abra o iniciar.bat para o instalar)")
    print("TUDO OK" if ok else "HOUVE PROBLEMAS")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
