"""Controlo de fonemas/sílabas por nota, comum a todos os motores (UTAU, DiffSinger, NNSVS/HTS).

Cada nota pode ter:
  phonemes – fonemas à mão, separados por espaço («k a», «sh i», «HH AH»); vazio = automático
  cons     – multiplicador da duração da consonante (1.0 = normal; 2.0 = o dobro; 0.5 = metade)
Além disso o projeto tem um dicionário do utilizador («letra = fonemas») que vale para todas as notas com essa letra.
"""
from __future__ import annotations

from dataclasses import replace


def parse_dict(text: str) -> dict[str, str]:
    """Linhas «letra = fonema fonema»; # começa um comentário."""
    out = {}
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), " ".join(v.split())
        if k and v:
            out[k] = v
    return out


def cv_from_vcv(text: str) -> str:
    """Remove o prefixo de ligação VCV («- ka» / «a ka») e devolve o símbolo CV («ka»)."""
    value = " ".join((text or "").strip().split())
    if not value:
        return value
    parts = value.split()
    if len(parts) >= 2:
        first = parts[0].lower()
        if first == "-" or (len(first) == 1 and first in "aiueo"):
            return " ".join(parts[1:])
    return value


def convert_vcv_project_to_cv(project) -> int:
    """Converte letras/fonemas VCV num projeto para CV e muda o phonemizer do projeto."""
    project.engine = dict(project.engine or {})
    project.engine["phonemizer"] = "cv"
    changed = 0

    for track in getattr(project, "tracks", []):
        for note in getattr(track, "notes", []):
            lyric = cv_from_vcv(str(getattr(note, "lyric", "") or ""))
            if lyric != getattr(note, "lyric", ""):
                note.lyric = lyric
                changed += 1
            phonemes = cv_from_vcv(str(getattr(note, "phonemes", "") or ""))
            if phonemes != getattr(note, "phonemes", ""):
                note.phonemes = phonemes
                changed += 1

    lines = []
    for raw in str((project.engine or {}).get("user_dict", "") or "").splitlines():
        text = raw.split("#", 1)[0].strip()
        if "=" not in text:
            if raw.strip():
                lines.append(raw)
            continue
        key, value = text.split("=", 1)
        converted = cv_from_vcv(value)
        if converted != " ".join(value.strip().split()):
            changed += 1
        comment = raw[len(raw.split("#", 1)[0]):] if "#" in raw else ""
        lines.append(f"{key.strip()} = {converted}{comment}")
    project.engine["user_dict"] = "\n".join(lines)
    return changed


def effective(notes, opts: dict) -> list:
    """Cópias das notas com os fonemas do dicionário do utilizador onde a nota não tem os seus."""
    d = parse_dict(opts.get("user_dict", ""))
    out = []
    for n in notes:
        ph = (getattr(n, "phonemes", "") or "").strip()
        if not ph and d:
            ph = d.get(n.lyric.strip(), "") or d.get(n.lyric.strip().lower(), "")
        out.append(replace(n, phonemes=ph) if ph != getattr(n, "phonemes", "") else n)
    return out


def utau_alias(bank, n) -> str:
    """Alias a usar num voicebank UTAU: os fonemas escritos à mão (como alias, colados ou com espaços)."""
    ph = (getattr(n, "phonemes", "") or "").strip()
    if not ph:
        return n.lyric
    toks = ph.split()
    for c in (ph, "".join(toks), " ".join(toks), "-" .join(toks)):
        if bank.lookup(c):
            return c
    return n.lyric


# ------------------------------------------------- estimativa para a vista de timing (UI)
CONS_DUR = 0.07   # s por consoante antes do início da nota (igual ao DiffSinger; `cons` multiplica isto)
_VOWEL_START = set("aeiouáàâãéêíóôõúäöüɑəɛɪɔʊʌ@AEIOU")


def _is_vowel(tok: str) -> bool:
    return bool(tok) and tok[0] in _VOWEL_START


def split_note(note) -> tuple[list[str], list[str]]:
    """(consoantes iniciais, resto) de uma nota, só para mostrar o timing no piano roll.

    Usa os fonemas à mão se existirem; senão uma estimativa pela letra (romaji/kana ou inglês simples).
    Mesma regra do DiffSinger: a última unidade fica sempre no corpo da sílaba."""
    import re

    ph = (getattr(note, "phonemes", "") or "").split()
    if not ph:
        from core.phonemizers import romaji_of
        lyric = (note.lyric or "").strip()
        if not lyric or not lyric[0].isalpha():
            return [], [lyric or "-"]
        ph = re.findall(r"sh|ch|ts|[kgnhmrbp]y|[a-z]", romaji_of(lyric)[0].lower()) or [lyric]
    k = 0
    while k < len(ph) - 1 and not _is_vowel(ph[k]):
        k += 1
    return ph[:k], ph[k:]
