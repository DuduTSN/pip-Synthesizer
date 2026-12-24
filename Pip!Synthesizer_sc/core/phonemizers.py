"""Phonemizers: transformam as notas (letra) em segmentos de voicebank (aliases).

Cada phonemizer devolve uma lista de Segment (que amostra tocar, onde, a que pitch)
e o conjunto de letras sem alias no voicebank.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.voicebank import OtoEntry


@dataclass
class Segment:
    entry: OtoEntry
    start: float        # s – instante em que a preutterance da amostra "cai"
    end: float          # s – fim nominal
    pitch: float        # MIDI
    note_start: float   # s – início da nota original (para vibrato)
    note_end: float
    alias: str = ""
    kind: str = "cv"    # cv | vc
    cons: float = 1.0   # multiplicador da consonante (nota.cons)


# ----------------------------------------------------------------- kana/romaji
_VOW = "aiueo"
_ROWS = {
    "": "あいうえお", "k": "かきくけこ", "g": "がぎぐげご", "s": "さしすせそ", "z": "ざじずぜぞ",
    "t": "たちつてと", "d": "だぢづでど", "n": "なにぬねの", "h": "はひふへほ", "b": "ばびぶべぼ",
    "p": "ぱぴぷぺぽ", "m": "まみむめも", "r": "らりるれろ", "y": "や*ゆ*よ", "w": "わ***を",
}
KANA2ROMAJI: dict[str, list[str]] = {}
for _c, _ks in _ROWS.items():
    for _v, _k in zip(_VOW, _ks):
        if _k != "*":
            KANA2ROMAJI.setdefault(_k, []).append(_c + _v)
KANA2ROMAJI["ん"] = ["n"]
for _k, _vs in {"し": ["shi", "si"], "ち": ["chi", "ti"], "つ": ["tsu", "tu"], "ふ": ["fu", "hu"],
                "じ": ["ji", "zi"], "ぢ": ["di", "ji"], "づ": ["du", "zu"]}.items():
    KANA2ROMAJI[_k] = _vs
_ALT = {"sh": "sy", "ch": "ty", "j": "zy"}
for _p, _b in [("ky", "き"), ("gy", "ぎ"), ("sh", "し"), ("j", "じ"), ("ch", "ち"), ("ny", "に"),
               ("hy", "ひ"), ("my", "み"), ("ry", "り"), ("by", "び"), ("py", "ぴ")]:
    for _v, _s in (("a", "ゃ"), ("u", "ゅ"), ("o", "ょ")):
        KANA2ROMAJI[_b + _s] = [_p + _v] + ([_ALT[_p] + _v] if _p in _ALT else [])
ROMAJI2KANA: dict[str, str] = {}
for _k, _lst in KANA2ROMAJI.items():
    for _r in _lst:
        ROMAJI2KANA.setdefault(_r, _k)


def _hira(s: str) -> str:
    return "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in s)


def kana_to_romaji(text: str) -> str:
    """Converte hiragana/katakana em romaji, mantendo espaços e pontuação."""
    out = []
    i = 0
    text = text.strip()
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            out.append(ch)
            i += 1
            continue
        hira = _hira(text[i:i + 2])
        if len(hira) >= 2 and hira in KANA2ROMAJI:
            out.append(KANA2ROMAJI[hira][0])
            i += 2
            continue
        hira = _hira(ch)
        if hira in KANA2ROMAJI:
            out.append(KANA2ROMAJI[hira][0])
        elif hira in ("っ", "ッ"):
            out.append("-")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def romaji_to_hiragana(text: str) -> str:
    """Converte romaji em hiragana, preservando espaços e texto que não é japonês."""
    text = text.strip().lower()
    keys = sorted(ROMAJI2KANA, key=len, reverse=True)
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            out.append(ch)
            i += 1
            continue
        if ch in ".,;:!?-~/\\\"'()[]{}":
            out.append(ch)
            i += 1
            continue
        if (ch.isalpha() and ch not in "a eioun".replace(" ", "")
                and i + 1 < len(text) and text[i + 1] == ch):
            out.append("っ")
            i += 1
            continue
        match = None
        for key in keys:
            if text.startswith(key, i):
                if key == "n" and i + 1 < len(text) and text[i + 1] not in "aeiou":
                    match = key
                elif key != "n":
                    match = key
                if match:
                    break
        if match:
            out.append(ROMAJI2KANA[match])
            i += len(match)
            continue
        if ch == "n":
            out.append("ん")
            i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def convert_track_lyrics(track, direction: str) -> int:
    """Converte as letras das notas da faixa: «romaji_to_hiragana» ou «kana_to_romaji»."""
    converter = romaji_to_hiragana if direction == "romaji_to_hiragana" else kana_to_romaji
    changed = 0
    for note in getattr(track, "notes", []):
        old = str(getattr(note, "lyric", "") or "")
        new = converter(old)
        if new != old:
            note.lyric = new
            changed += 1
    return changed


def romaji_of(lyric: str) -> list[str]:
    t = _hira(lyric.strip())
    return KANA2ROMAJI.get(t) or [t.lower()]


def kana_of(lyric: str) -> list[str]:
    t = _hira(lyric.strip())
    if t in KANA2ROMAJI:
        return [t]
    k = ROMAJI2KANA.get(t.lower())
    return [k] if k else []


def candidates(lyric: str) -> list[str]:
    """Todas as grafias plausíveis da sílaba: como escrita, romaji (e variantes), hiragana."""
    base = lyric.strip()
    out = [base]
    pool = [base.lower()] + romaji_of(base) + kana_of(base)
    for k in kana_of(base):
        pool += KANA2ROMAJI.get(k, [])
    for x in pool:
        if x and x not in out:
            out.append(x)
    return out


def vowel_of(lyric: str) -> str:
    r = romaji_of(lyric)[0]
    if r and r[-1] in _VOW:
        return r[-1]
    return "n" if r.endswith("n") else ""


def cons_of(lyric: str) -> str:
    r = romaji_of(lyric)[0]
    return r[:-1] if r and r[-1] in _VOW else r


# ---------------------------------------------------------------- phonemizers
class Phonemizer:
    id = ""
    name = ""
    description = ""

    def __init__(self, opts: dict):
        self.opts = opts
        self.prefix = opts.get("alias_prefix", "") or ""
        self.suffix = opts.get("alias_suffix", "") or ""

    def _find(self, bank, cands):
        for c in cands:
            seen = []
            for a in (self.prefix + c + self.suffix, c + self.suffix, self.prefix + c, c):
                if a in seen:
                    continue
                seen.append(a)
                e = bank.lookup(a)
                if e:
                    return e, a
        return None, ""

    @staticmethod
    def _seg(entry, alias, start, end, n, spb, kind="cv") -> Segment:
        return Segment(entry, start, end, float(n.pitch), n.start * spb, n.end * spb, alias, kind,
                       float(getattr(n, "cons", 1.0) or 1.0))

    def process(self, notes, spb, bank):  # -> (segments, missing)
        raise NotImplementedError


class DirectPhonemizer(Phonemizer):
    id = "direct"
    name = "Direto (alias = letra)"
    description = ("Usa a letra exatamente como alias do voicebank. Bom para bancos com aliases "
                   "personalizados ou quando quer controlo total.")

    def process(self, notes, spb, bank):
        segs, missing = [], set()
        for n in notes:
            e, a = self._find(bank, [n.lyric.strip()])
            if e is None:
                missing.add(n.lyric)
                continue
            segs.append(self._seg(e, a, n.start * spb, n.end * spb, n, spb))
        return segs, missing


class CVPhonemizer(Phonemizer):
    id = "cv"
    name = "CV (com conversão romaji ↔ kana)"
    description = ("Uma amostra por nota. Aceita a letra em romaji ou hiragana/katakana e tenta "
                   "as grafias alternativas (shi/si, chi/ti, tsu/tu, fu/hu, ji/zi…). "
                   "Suporta prefixo/sufixo de alias (ex.: ' A3').")

    def process(self, notes, spb, bank):
        segs, missing = [], set()
        for n in notes:
            e, a = self._find(bank, candidates(n.lyric))
            if e is None:
                missing.add(n.lyric)
                continue
            segs.append(self._seg(e, a, n.start * spb, n.end * spb, n, spb))
        return segs, missing


class VCVPhonemizer(Phonemizer):
    id = "vcv"
    name = "VCV (japonês: «a ka», «- ka»)"
    description = ("Para bancos VCV: usa «vogal_anterior + CV» quando há nota anterior ligada, "
                   "«- CV» no início de frase, e CV simples como alternativa.")

    def process(self, notes, spb, bank):
        segs, missing = [], set()
        gap = float(self.opts.get("join_gap_ms", 20)) / 1000.0  # igual ao critério do resampler (make_plan)
        for i, n in enumerate(notes):
            cands = candidates(n.lyric)
            joined = i > 0 and (n.start - notes[i - 1].end) * spb <= gap + 1e-6
            e, a = None, ""
            if joined:
                v = vowel_of(notes[i - 1].lyric)
                if v:
                    e, a = self._find(bank, [f"{v} {c}" for c in cands])
            else:
                e, a = self._find(bank, [f"- {c}" for c in cands])
            if e is None:
                e, a = self._find(bank, cands)
            if e is None:
                missing.add(n.lyric)
                continue
            segs.append(self._seg(e, a, n.start * spb, n.end * spb, n, spb))
        return segs, missing


class CVVCPhonemizer(Phonemizer):
    id = "cvvc"
    name = "CVVC («ka» + «a k»)"
    description = ("CV em cada nota mais uma amostra VC («vogal consoante») no fim da nota, "
                   "antes da consoante seguinte. No fim de frase usa «a R» / «a -» se existir.")

    def process(self, notes, spb, bank):
        segs, missing = [], set()
        for i, n in enumerate(notes):
            e, a = self._find(bank, candidates(n.lyric))
            if e is None:
                missing.add(n.lyric)
                continue
            d = n.length * spb
            cv_end = n.end * spb
            vc = None
            nxt = notes[i + 1] if i + 1 < len(notes) else None
            v = vowel_of(n.lyric)
            if v and d >= 0.12:
                if nxt is not None and (nxt.start - n.end) * spb <= 0.05:
                    c = cons_of(nxt.lyric)
                    if c:
                        ve, va = self._find(bank, [f"{v} {c}"])
                        if ve:
                            ln = min(0.15, 0.4 * d)
                            vc = (ve, va, nxt.start * spb - ln, nxt.start * spb)
                else:
                    ve, va = self._find(bank, [f"{v} R", f"{v} -"])
                    if ve:
                        ln = min(0.12, 0.3 * d)
                        vc = (ve, va, n.end * spb - ln, n.end * spb)
            if vc:
                cv_end = vc[2]
            segs.append(self._seg(e, a, n.start * spb, cv_end, n, spb))
            if vc:
                segs.append(self._seg(vc[0], vc[1], vc[2], vc[3], n, spb, "vc"))
        return segs, missing


PHONEMIZERS = {c.id: c for c in (CVPhonemizer, DirectPhonemizer, VCVPhonemizer, CVVCPhonemizer)}
