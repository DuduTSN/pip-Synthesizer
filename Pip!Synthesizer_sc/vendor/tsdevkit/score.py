"""Partitura mínima + conversão kana -> fonemas + leitura de UST / JSON."""
from __future__ import annotations
import json
import re
from dataclasses import dataclass, field
from typing import Optional

NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
_NOTE_RE = re.compile(r"^([A-Ga-g])([#b]?)(-?\d+)$")
_BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi_to_name(m: int) -> str:
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def name_to_midi(s: str) -> int:
    m = _NOTE_RE.match(s.strip())
    if not m:
        raise ValueError(f"nota inválida: {s}")
    n, acc, octv = m.groups()
    return (int(octv) + 1) * 12 + _BASE[n.upper()] + (1 if acc == "#" else -1 if acc == "b" else 0)


# ---------------------------------------------------------------- kana -> fonemas
_V = {"a": "a", "i": "i", "u": "u", "e": "e", "o": "o"}
_ROWS = {
    "": "あいうえお", "k": "かきくけこ", "g": "がぎぐげご", "s": "さしすせそ", "z": "ざじずぜぞ",
    "t": "たちつてと", "d": "だぢづでど", "n": "なにぬねの", "h": "はひふへほ", "b": "ばびぶべぼ",
    "p": "ぱぴぷぺぽ", "m": "まみむめも", "r": "らりるれろ",
}
_SPECIAL = {  # sílaba -> [fonemas]
    "し": ["sh", "i"], "ち": ["ch", "i"], "つ": ["ts", "u"], "ふ": ["f", "u"], "じ": ["j", "i"], "ぢ": ["j", "i"],
    "づ": ["z", "u"], "や": ["y", "a"], "ゆ": ["y", "u"], "よ": ["y", "o"], "わ": ["w", "a"], "を": ["o"], "ゐ": ["i"], "ゑ": ["e"],
    "ん": ["N"], "っ": ["cl"], "ゔ": ["v", "u"],
}
_YOON_C = {"き": "ky", "ぎ": "gy", "し": "sh", "じ": "j", "ち": "ch", "ぢ": "j", "に": "ny", "ひ": "hy", "び": "by", "ぴ": "py",
           "み": "my", "り": "ry", "て": "ty", "で": "dy", "ふ": "f"}
_SMALL = {"ゃ": "a", "ゅ": "u", "ょ": "o", "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o"}
KANA: dict[str, list[str]] = {}
for c, chars in _ROWS.items():
    for ch, v in zip(chars, "aiueo"):
        if ch in _SPECIAL:
            continue
        KANA[ch] = ([c, v] if c else [v])
KANA.update(_SPECIAL)


def kata_to_hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def _mora_phones(base: str, small: str) -> list[str] | None:
    """Base + kana pequena (きゃ, いぇ, つぁ, うぃ, ゔぁ…). None se não formar mora."""
    v = _SMALL[small]
    if base in _YOON_C:
        return [_YOON_C[base], v]
    if base not in KANA:
        return None
    bp = KANA[base]
    if len(bp) == 1 and bp[0] in VOWELS:
        bv = bp[0]
        if bv == v:                      # うぅ, いぃ → vogal longa
            return [bv]
        if base == "う":                 # うぃ/うぇ/うぉ → w + vogal (como no Sinsy)
            return ["w", v]
        if base == "い":                 # いぇ → y + e
            return ["y", v]
        return [bv, v]                   # あぃ, おぇ… → duas vogais
    if bp[-1] in VOWELS:                 # つぁ → ts a, ゔぁ → v a, しぇ → sh e
        return bp[:-1] + [v]
    return list(bp)                      # ん/っ + kana pequena: emite o que há


# aspas curvas: algumas bases usam-nas como marcador gráfico sem valor fonético
# (ex.: 「波音リツ Normal」 prefixa a nota com ’ — a pronúncia é a mesma sem ele)
_SMART_QUOTES = "\u2018\u2019\u201c\u201d"


def lyric_to_phones(lyric: str) -> list[str]:
    """Aceita hiragana/katakana (uma ou várias moras), ou fonemas separados por espaço."""
    lyric = lyric.strip().translate({ord(c): None for c in _SMART_QUOTES}).strip()
    if " " in lyric:
        return lyric.split()
    if lyric in _PHONEMES:          # fonema escrito tal como é (cl, br, sil, pau…)
        return [lyric]
    h = kata_to_hira(lyric)
    if h and re.fullmatch(r"[A-Za-z']+", h):    # romaji (kai, kan, kya…)
        return _romaji(h.lower().replace("'", ""))
    out: list[str] = []
    i, n = 0, len(h)
    while i < n:
        # mora com kana pequena: base + pequena (いぇ, きゃ, つぁ, うお não — ver abaixo)
        if i + 1 < n and h[i + 1] in _SMALL:
            ph = _mora_phones(h[i], h[i + 1])
            if ph is not None:
                out += ph
                i += 2
                continue
        ch = h[i]
        if ch in KANA:                    # inclui ん→N, っ→cl, う→u, お→o (うお = duas moras)
            out += KANA[ch]
        elif ch in "ゃゅょ":               # kana pequena avulsa (Sinsy: ゃ → y a)
            out += ["y", _SMALL[ch]]
        elif ch in _SMALL:                # ぁ ぃ ぅ ぇ ぉ avulsos
            out.append(_SMALL[ch])
        elif ch in "ー+~-" or ch in "、。・":  # prolongação/pausa gráfica: sem fonema novo
            pass
        else:
            raise ValueError(f"letra desconhecida: {lyric!r}")
        i += 1
    return out or ["a"]


_ROM_C = ("ky", "gy", "sh", "ch", "ts", "ty", "dy", "ny", "hy", "by", "py", "my", "ry")


def _romaji(s: str) -> list[str]:
    """Romaji → fonemas: 'kai' → k a i, 'kan' → k a N, 'kya' → ky a, 'kka' → cl k a."""
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        j = i
        while j < n and s[j] not in "aiueo":
            j += 1
        if j >= n:                        # sem vogal no fim: só «n» é válido (→ ん)
            if s[i:] and set(s[i:]) == {"n"}:
                out.append("N")
                i = j
                continue
            raise ValueError(f"romaji desconhecido: {s}")
        cons, vow = s[i:j], s[j]
        i = j + 1
        if not cons:
            out.append(vow)
            continue
        if len(cons) >= 2 and cons[0] == cons[1]:   # consoante duplicada = sokuon
            if cons[0] == "n":                      # nn → ん + n
                out += ["N"] * (len(cons) - 1)
            else:
                out.append("cl")
            cons = cons[1:]
        while cons:
            if len(cons) >= 2 and cons[:2] in _ROM_C:
                out.append(cons[:2])
                cons = cons[2:]
            elif cons[0] == "n" and len(cons) > 1:  # n antes de consoante = ん
                out.append("N")
                cons = cons[1:]
            else:
                out.append(cons[0])
                cons = cons[1:]
        out.append(vow)
    return out


VOICELESS = {"k", "ky", "s", "sh", "t", "ty", "ch", "ts", "h", "hy", "f", "p", "py", "cl", "br", "pau", "sil"}
VOWELS = set("aiueo")
SILENCE = {"sil", "pau"}
# fonemas que podem aparecer escritos literalmente na letra
_PHONEMES = VOICELESS | VOWELS | {"N", "NG", "v", "w", "y", "z", "j", "b", "by", "d", "dy",
                                  "g", "gy", "m", "my", "n", "ny", "p", "r", "ry"}


# ---------------------------------------------------------------- partitura
@dataclass
class Note:
    pitch: Optional[int]           # MIDI; None = pausa
    length: float                  # em semínimas (beats de 1/4)
    lyric: str = ""                # kana | "R" (pausa) | "ー"/"+" (continua vogal anterior)
    dynamic: str = "n"
    phones: Optional[list] = None  # forçar fonemas


@dataclass
class Score:
    tempo: float = 120.0
    beat: tuple = (4, 4)
    key: int = 0
    notes: list = field(default_factory=list)

    def sec_per_quarter(self):
        return 60.0 / self.tempo

    @staticmethod
    def from_json(path_or_dict) -> "Score":
        d = path_or_dict if isinstance(path_or_dict, dict) else json.load(open(path_or_dict, encoding="utf-8"))
        b = tuple(int(x) for x in str(d.get("beat", "4/4")).split("/"))
        sc = Score(float(d.get("tempo", 120)), b, int(d.get("key", 0)))
        for n in d["notes"]:
            p = n.get("pitch")
            if isinstance(p, str):
                p = None if p.upper() == "R" else name_to_midi(p)
            sc.notes.append(Note(p, float(n["len"]), n.get("lyric", "R" if p is None else "あ"), n.get("dynamic", "n"), n.get("phones")))
        return sc

    @staticmethod
    def from_ust(path: str) -> "Score":
        raw = None
        for enc in ("utf-8-sig", "cp932", "shift_jis"):
            try:
                raw = open(path, encoding=enc).read()
                break
            except UnicodeDecodeError:
                continue
        sec = None
        notes, tempo = [], 120.0
        cur = {}
        def flush():
            if sec and sec.startswith("#") and sec[1:].isdigit() and cur:
                notes.append(dict(cur))
        for line in raw.splitlines():
            line = line.strip()
            m = re.match(r"^\[(.*)\]$", line)
            if m:
                flush(); cur.clear(); sec = m.group(1); continue
            if "=" in line:
                k, v = line.split("=", 1)
                cur[k] = v
                if k == "Tempo" and sec == "#SETTING":
                    tempo = float(v)
        flush()
        sc = Score(tempo)
        first = True
        for n in notes:
            if first and "Tempo" in n:
                sc.tempo = float(n["Tempo"]); first = False
            L = int(n.get("Length", 480)) / 480.0
            ly = n.get("Lyric", "あ")
            if ly.upper() == "R" or ly == "":
                sc.notes.append(Note(None, L, "R"))
            else:
                sc.notes.append(Note(int(n.get("NoteNum", 60)), L, ly.split()[-1]))
        return sc
