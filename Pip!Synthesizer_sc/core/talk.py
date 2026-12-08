"""Motor de fala (TALK VOICE) baseado em PSOLA + voicebanks UTAU.

Converte frases de texto em sequência de segmentos (aliases do voicebank)
e sintetiza com o mesmo motor PSOLA usado no canto.

Texto japonês (hiragana/katakana) é lido mora a mora, como escrita normal
(sem precisar de espaços). Romaji continua a aceitar tokens separados por espaço.
"""
from __future__ import annotations

import re
import unicodedata

import numpy as np

from core.phonemizers import candidates
from core.project import Note, Phrase, Track
from core.synth import SR


# --------------------------------------------------------------------------- mora / sílabas
_VOWELS_LATIN = set("aeiouáéíóúàèìòùâêîôûãõäëïöüAEIOUÁÉÍÓÚÀÈÌÒÙÂÊÎÔÛÃÕÄËÏÖÜ")

# Hiragana / katakana ranges
def _is_kana(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3040 <= o <= 0x309F   # hiragana
        or 0x30A0 <= o <= 0x30FF  # katakana
        or 0x31F0 <= o <= 0x31FF  # katakana phonetic extensions
        or ch in "ー゛゜"
    )


# Small kana that combine with previous mora (きゃ, しゅ, ちょ, …)
_SMALL_KANA = set("ゃゅょぁぃぅぇぉャュョァィゥェォ")
# Sokuon (っ) and n (ん) are their own mora units in UTAU-style banks
_SOKUON = set("っッ")


def _kana_moras(text: str) -> list[str]:
    """Divide hiragana/katakana em moras (inclui digrafos tipo きゃ)."""
    text = unicodedata.normalize("NFC", text)
    moras: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace() or ch in "。、．，！？!?…「」『』（）()[]{}「」·・":
            i += 1
            continue
        if not _is_kana(ch):
            # carácter não-kana: devolve o resto ao tokenizer latino
            break
        # sokuon sozinho
        if ch in _SOKUON:
            moras.append(ch)
            i += 1
            continue
        # mora base + possible small kana / choonpu
        mora = ch
        i += 1
        if i < n and text[i] in _SMALL_KANA:
            mora += text[i]
            i += 1
        # prolonged sound mark sticks to previous mora
        if i < n and text[i] == "ー":
            mora += text[i]
            i += 1
        moras.append(mora)
    return moras


def _latin_tokens(text: str) -> list[str]:
    """Romaji / português: espaços → tokens; senão divisão silábica simples."""
    text = text.strip()
    if not text:
        return []
    if " " in text or "\t" in text:
        return [t for t in re.split(r"\s+", text) if t]

    tokens: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text[i].isspace() or text[i] in ".,;:!?…«»\"'()[]{}":
            i += 1
            continue
        start = i
        while i < n and text[i] not in _VOWELS_LATIN and not text[i].isspace() and not _is_kana(text[i]):
            i += 1
        while i < n and text[i] in _VOWELS_LATIN:
            i += 1
        if i == start:
            i += 1
        tok = text[start:i].strip()
        if tok:
            tokens.append(tok)
    return tokens


def tokenize(text: str) -> list[str]:
    """Tokeniza texto misto: kana → moras; resto → sílabas/romaji."""
    text = (text or "").strip()
    if not text:
        return []

    # Se há espaços, respeitar (útil para romaji e para forçar cortes)
    if re.search(r"\s", text):
        out: list[str] = []
        for part in re.split(r"\s+", text):
            if not part:
                continue
            if all(_is_kana(c) or c in "ー゛゜" for c in part):
                out.extend(_kana_moras(part))
            else:
                out.extend(_latin_tokens(part) or [part])
        return out

    # Sem espaços: percorrer e alternar blocos kana / não-kana
    out = []
    i, n = 0, len(text)
    while i < n:
        if text[i].isspace() or text[i] in "。、．，！？!?…「」『』（）()[]{}":
            i += 1
            continue
        if _is_kana(text[i]) or text[i] == "ー":
            j = i
            while j < n and (_is_kana(text[j]) or text[j] == "ー"):
                j += 1
            out.extend(_kana_moras(text[i:j]))
            i = j
        else:
            j = i
            while j < n and not _is_kana(text[j]) and not text[j].isspace():
                j += 1
            out.extend(_latin_tokens(text[i:j]) or [text[i:j]])
            i = j
    return out


# --------------------------------------------------------------------------- prosódia
_PARTICLES = {
    # partículas japonesas comuns — costumam ser mais graves / curtas
    "は", "が", "を", "に", "で", "と", "も", "へ", "や", "か", "の", "ね", "よ", "わ",
    "さ", "ぞ", "な", "だ", "です", "ます",
}


def _is_question(text: str) -> bool:
    t = (text or "").strip()
    return t.endswith("?") or t.endswith("？") or t.endswith("か") or t.endswith("の？")


def _mora_duration(tok: str, base_dur_s: float, emphasis: float) -> float:
    """Duração por mora — um pouco mais natural do que um valor fixo."""
    dur = base_dur_s
    if tok in ("ん", "ン"):
        dur *= 0.75
    elif tok in ("っ", "ッ"):
        dur *= 0.55
    elif "ー" in tok:
        dur *= 1.4
    elif tok in _PARTICLES:
        dur *= 0.85
    else:
        # vogais abertas um pouco mais longas
        if any(v in tok for v in "あかさたなはまやらわアカサタナハマヤラワaA"):
            dur *= 1.05
        dur *= 0.92 + 0.03 * min(len(tok), 4)
    dur *= 0.9 + 0.2 * emphasis
    return max(0.05, dur)


def _accent_pattern(n: int, question: bool, emphasis: float, rng: np.random.Generator) -> np.ndarray:
    """Contorno em *cêntimos* (relativo à nota base) para uma frase.

    Modelo simplificado inspirado em fala japonesa:
    - arranque médio/alto
    - um ou dois núcleos de acento (queda depois do pico)
    - declinação global ao longo da frase
    - pergunta: subida final
    - microvariação (humanização)
    """
    if n <= 0:
        return np.zeros(0)

    t = np.linspace(0.0, 1.0, n)
    # Declinação global (fala declarativa)
    # Valores em CÊNTIMOS (100 = 1 semitom). Amplitude maior para o PSOLA notar.
    decl = 180.0 * (1.0 - t)   # declinação ~1.8 st

    peak_pos = 0.12 + 0.25 * float(rng.random())
    peak_width = 0.18 + 0.1 * float(rng.random())
    accent = 280.0 * np.exp(-0.5 * ((t - peak_pos) / peak_width) ** 2)

    if n >= 8:
        peak2 = 0.55 + 0.1 * float(rng.random())
        accent += 120.0 * np.exp(-0.5 * ((t - peak2) / 0.12) ** 2)

    accent *= 0.75 + 0.9 * emphasis
    decl *= 0.7 + 0.8 * emphasis

    cents = accent + decl - 90.0

    if question:
        tail = np.clip((t - 0.60) / 0.40, 0.0, 1.0)
        cents = cents + tail * (320.0 + 100.0 * emphasis)  # sobe ~3+ st
    else:
        tail = np.clip((t - 0.75) / 0.25, 0.0, 1.0)
        cents = cents - tail * 120.0

    cents = cents + rng.normal(0.0, 18.0 + 12.0 * emphasis, size=n)

    # Suavizar
    if n >= 3:
        kernel = np.array([0.2, 0.6, 0.2])
        pad = np.pad(cents, (1, 1), mode="edge")
        cents = np.convolve(pad, kernel, mode="valid")

    return cents.astype(np.float64)


def phrases_to_notes_and_curve(
    phrases: list[Phrase],
    tempo: float = 120.0,
    base_pitch: int = 60,
    seed: int | None = None,
) -> tuple[list[Note], list[list[float]]]:
    """Converte frases em notas com pitch variável + curva fina em cêntimos.

    O PSOLA usa o pitch MIDI de cada nota (seg.pitch) como base. Por isso a
    entoação principal vai nas notas (vários semitons). A curva em cêntimos
    só acrescenta microvariação entre moras.
    """
    rng = np.random.default_rng(seed)
    notes: list[Note] = []
    curve: list[list[float]] = []  # [[beat, cents], ...]
    beat = 0.0
    spb = 60.0 / max(tempo, 1.0)
    midi_base = float(max(48, min(72, base_pitch)))

    for ph in phrases:
        tokens = tokenize(ph.text)
        if not tokens:
            beat += max(0.0, ph.pause_after) / spb
            continue

        base_dur_s = 0.145 / max(ph.speed, 0.25)
        question = _is_question(ph.text)
        cents = _accent_pattern(len(tokens), question, ph.emphasis, rng)
        cents = cents + 100.0 * ph.pitch

        for i, tok in enumerate(tokens):
            dur_s = _mora_duration(tok, base_dur_s, ph.emphasis)
            length_beats = max(0.04, dur_s / spb)

            c = float(cents[i])
            if tok in _PARTICLES:
                c -= 40.0

            # Pitch principal NA NOTA (semitons) — isto o PSOLA aplica de certeza
            semi = c / 100.0
            note_pitch = int(round(np.clip(midi_base + semi, 48, 76)))

            notes.append(Note(
                start=beat,
                length=length_beats,
                pitch=note_pitch,
                lyric=tok,
                phonemes="",
                cons=1.0,
            ))

            micro = float(rng.normal(0, 15))
            curve.append([beat, micro])
            curve.append([beat + 0.5 * length_beats, micro + float(rng.normal(0, 8))])
            curve.append([beat + length_beats * 0.98, micro * 0.5])

            beat += length_beats

        if ph.pause_after > 0.05 and curve:
            curve.append([beat + 0.01, 0.0])

        beat += max(0.0, ph.pause_after) / spb

    return notes, curve



def phrases_to_notes(phrases: list[Phrase], tempo: float = 120.0,
                     base_pitch: int = 60) -> list[Note]:
    notes, _ = phrases_to_notes_and_curve(phrases, tempo=tempo, base_pitch=base_pitch)
    return notes


def sync_notes_to_track(track: Track, tempo: float = 120.0) -> list[Note]:
    """Gera notas + curva de pitch a partir das frases e grava na faixa."""
    notes, curve = phrases_to_notes_and_curve(
        track.phrases or [], tempo=tempo, base_pitch=60,
    )
    track.notes = notes
    track.pitch = curve
    return notes


def render_talk_track(opts: dict, track: Track, tempo: float, bank, synth,
                      progress=None, cancel=None) -> tuple[np.ndarray, set]:
    """Sintetiza uma faixa TALK VOICE. Devolve (áudio mono, tokens sem alias)."""
    from core.engine import forced_engine, render_track

    notes = sync_notes_to_track(track, tempo=tempo)
    if not notes:
        return np.zeros(SR // 2, dtype=np.float32), set()

    talk_opts = dict(opts)
    # Motor TALK dedicado: PSOLA por frases — ou o motor PSOLA que o cantor impôs
    # («engine=»). WORLD e resampler externo não servem à fala.
    eid = forced_engine(bank)
    talk_opts["resampler"] = eid if eid in ("psola_phrase", "psola_note") else "psola_phrase"
    # Portamento moderado liga as moras; sem vibrato de canto
    talk_opts["portamento_ms"] = 55.0
    talk_opts["vibrato_depth"] = 0.0
    talk_opts["humanize"] = 0.25
    talk_opts["join_gap_ms"] = 10.0

    audio, missing = render_track(
        talk_opts, notes, tempo, bank, synth,
        progress=progress, pitch=track.pitch or [], cancel=cancel,
        from_sec=0.0, skip_earlier=False, collect=True,
    )
    return audio, missing
