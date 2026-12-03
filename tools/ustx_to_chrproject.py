"""Converte um projeto OpenUtau (.ustx) em .chrproject do pip!Synthesizer.

Uso:  python tools/ustx_to_chrproject.py entrada.ustx [saida.chrproject]
Requer:  python -m pip install pyyaml

O que é convertido: tempo, compasso, faixas (nome, cantor, volume/pan/mute/solo) e notas
(posição, duração, altura, letra). Não é convertido: curvas de pitch, vibrato, expressões.
Letras especiais do OpenUtau: «+» e «+~» (prolongar a vogal anterior) são fundidas na nota
anterior quando são contíguas e têm a mesma altura; caso contrário viram uma nota com a vogal.
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

try:
    import yaml
except ImportError:
    sys.exit("Falta o PyYAML:  python -m pip install pyyaml")

from core.phonemizers import vowel_of  # noqa: E402
from core.project import TRACK_COLORS, Note, Project, Track  # noqa: E402

TICKS_PER_BEAT = 480  # OpenUtau: 480 ticks por semínima
SMALL_KANA = str.maketrans("", "", "ぁぃぅぇぉゃゅょァィゥェォャュョ")
CONT = {"+", "+~", "+-", "+*"}


def clean_lyric(s: str) -> str:
    s = str(s).strip()
    if len(s) > 1 and s[0] in "ぁぃぅぇぉゃゅょ" or s.endswith(tuple("ぁぃぅぇぉ")):
        # «ふぅ» → «ふ»: o romaji pip só conhece a sílaba principal
        base = s.translate(SMALL_KANA)
        if base:
            return base
    return s


def convert(path: str) -> Project:
    with open(path, "r", encoding="utf-8") as f:
        d = yaml.safe_load(f)

    tempos = d.get("tempos") or [{"bpm": d.get("bpm", 120)}]
    proj = Project(name=str(d.get("name") or os.path.splitext(os.path.basename(path))[0]),
                   tempo=float(tempos[0].get("bpm", 120)),
                   beats_per_bar=int(d.get("beat_per_bar", 4)))
    if len(tempos) > 1:
        print(f"AVISO: o projeto tem {len(tempos)} mudanças de tempo; só a primeira é usada.")

    proj.tracks = []
    for i, t in enumerate(d.get("tracks") or []):
        proj.tracks.append(Track(
            name=str(t.get("track_name") or f"Faixa {i + 1}"),
            singer_name=str(t.get("singer") or ""), singer_path="",
            color=TRACK_COLORS[i % len(TRACK_COLORS)],
            volume=1.0, pan=max(-1.0, min(1.0, float(t.get("pan", 0)) / 100.0)),
            mute=bool(t.get("mute", False)), solo=bool(t.get("solo", False))))
    if not proj.tracks:
        proj.tracks = [Track()]

    raw: dict[int, list[tuple[float, float, int, str]]] = {}
    for part in d.get("voice_parts") or []:
        ti = int(part.get("track_no", 0))
        off = int(part.get("position", 0))
        for n in part.get("notes") or []:
            raw.setdefault(ti, []).append((
                (off + int(n["position"])) / TICKS_PER_BEAT, int(n["duration"]) / TICKS_PER_BEAT,
                int(n["tone"]), str(n.get("lyric", "a"))))

    merged = 0
    for ti, notes in raw.items():
        if ti >= len(proj.tracks):
            continue
        out: list[Note] = []
        for start, length, tone, lyric in sorted(notes, key=lambda x: x[0]):
            if lyric.strip() in CONT:
                prev = out[-1] if out else None
                if prev and abs(prev.end - start) < 1e-6 and prev.pitch == tone:
                    prev.length += length
                    merged += 1
                    continue
                lyric = vowel_of(prev.lyric) if prev else "a"
                lyric = lyric if lyric in ("a", "i", "u", "e", "o", "n") else "a"
            out.append(Note(start, length, tone, clean_lyric(lyric)))
        proj.tracks[ti].notes = out
    print(f"{sum(len(t.notes) for t in proj.tracks)} notas em {len(proj.tracks)} faixa(s); "
          f"{merged} notas «+» fundidas.")
    return proj


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + ".chrproject"
    convert(src).save(dst)
    print("Criado:", dst)


if __name__ == "__main__":
    main()
