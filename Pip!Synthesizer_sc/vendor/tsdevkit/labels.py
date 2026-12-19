"""Gerador de labels full-context no formato "SVSS" (derivado do Sinsy), reconstruído a
partir das perguntas das árvores do voicebank de exemplo (ver docs/FORMATO_LABEL.md).

Layout (campos entre chavetas; delimitadores literais):

 {v|c|s|p|b}@{LL}^{L}-{C}+{R}={RR}_{LLok}%{Lopt}^{Copt}_{Ropt}~{RRok}-{fw}!{bw}[{p14}${p15}]{p16}
 /A:{len}-{fw}-{bw}@{lang}~{flag}                      sílaba anterior
 /B:{len}_{fw}_{bw}@{lang}|{flag}                      sílaba atual
 /C:{len}+{fw}+{bw}@{lang}&{flag}                      sílaba seguinte
 /D:{abs}!{rel}#{key}${beat}%{tempo}|{d6}&{len_s};{len96}-{d9}                nota anterior
 /E:{abs}]{rel}^{key}={beat}~{tempo}!{e6}@{len_s}#{len96}+{e9}]{...}            nota atual (ver E_FIELDS)
 /F:{abs}#{rel}#{key}-{beat}${tempo}${f6}+{len_s}%{len96};{f9}                nota seguinte
 /G:{len_syl}_{len_note} /H:... /I:...                                          frase ant./atual/seg.
 /J:{n_syl}~{n_note}@{n_phrase}                                                 música

Campos que nenhuma pergunta do voicebank usa são preenchidos com valores neutros ("xx" ou "0").
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from .score import Score, Note, midi_to_name, lyric_to_phones, VOICELESS, VOWELS

XX = "xx"

# Classe do fonema central – 1.º carácter do label.  O voicebank do CeVIO tem
# exactamente cinco perguntas `C-Phone_Language_Independent_*` com os padrões
# `v@*` (Vowel), `c@*` (Consonant), `s@*` (Silence), `p@*` (Pause) e `b@*`
# (Break), pelo que este carácter tem de ser a *classe* e não a flag de vozeio.
# Emitir 'v' para todas as vogais e consoantes vozeadas (e 'x' para as surdas)
# fazia `C-Phone_Language_Independent_Consonant` nunca disparar e dava falsos
# positivos em `..._Vowel` e em todas as perguntas com prefixo `v@`.


def phone_class(ph: str) -> str:
    """'v' vogal | 'c' consoante | 's' silêncio | 'p' pausa | 'b' break

    `N` (ん) conta como 'v': nas árvores do CeVIO há folhas que exigem
    `v@*` com centro `N` e `C-Phone_Boin` falso – só é possível se o motor
    do CeVIO classificar o nasal mora como vogal.
    """
    if ph == "sil":
        return "s"
    if ph == "pau":
        return "p"
    if ph == "br":
        return "b"
    if ph in VOWELS or ph == "N":
        return "v"
    return "c"                      # consoantes e o fecho cl


@dataclass
class Unit:
    kind: str                       # 'sil' | 'pau' | 'note'
    phones: list
    pitch: Optional[int]
    start_q: float                  # em semínimas desde a 1ª nota
    len_q: float
    cont: bool = False              # continuação de sílaba (ligadura)
    dynamic: str = "n"
    phrase: int = -1
    measure: int = -1


def build_units(score: Score, lead_sec: float = 0.4, tail_sec: float = 0.5) -> list:
    spq = score.sec_per_quarter()
    units = [Unit("sil", ["sil"], None, -lead_sec / spq, lead_sec / spq)]
    t = 0.0
    prev_vowel = None
    for n in score.notes:
        if n.pitch is None or n.lyric.upper() == "R":
            if units[-1].kind == "pau":
                units[-1].len_q += n.length
            else:
                units.append(Unit("pau", ["pau"], None, t, n.length))
            prev_vowel = None
        else:
            cont = n.lyric in ("ー", "+", "-", "~") or (n.phones == [] )
            if cont:
                ph = [prev_vowel] if prev_vowel else ["a"]
            else:
                ph = list(n.phones) if n.phones else lyric_to_phones(n.lyric)
            if ph and ph[-1] in VOWELS:
                prev_vowel = ph[-1]
            units.append(Unit("note", ph, n.pitch, t, n.length, cont, n.dynamic))
        t += n.length
    units.append(Unit("sil", ["sil"], None, t, tail_sec / spq))
    # ん (N) antes de velar (k/g) → NG – a mesma regra fonética do frontend do
    # CeVIO; sem ela as perguntas L/LL/R/RR-Phone_NG nunca disparam.
    for i, u in enumerate(units):
        if u.kind != "note":
            continue
        for j, p in enumerate(u.phones):
            if p != "N":
                continue
            nxt = u.phones[j + 1] if j + 1 < len(u.phones) else None
            if nxt is None and i + 1 < len(units) and units[i + 1].kind == "note" and units[i + 1].phones:
                nxt = units[i + 1].phones[0]
            if nxt in ("k", "ky", "g", "gy"):
                u.phones[j] = "NG"
    # frases e compassos
    mlen = score.beat[0] * 4.0 / score.beat[1]
    ph = 0
    for i, u in enumerate(units):
        if u.kind == "note":
            u.phrase = ph
            u.measure = int(u.start_q // mlen + 1e-9)
        elif i > 0 and units[i - 1].kind == "note":
            ph += 1
    return units


def _q96(q):
    return int(round(q * 24))


def _delta(a: Optional[int], b: Optional[int]) -> str:
    if a is None or b is None:
        return XX
    d = b - a
    return f"m{-d}" if d < 0 else str(d)


class LabelGenerator:
    def __init__(self, score: Score, units: list = None):
        self.sc = score
        self.units = units or build_units(score)
        self.spq = score.sec_per_quarter()
        self.mlen = score.beat[0] * 4.0 / score.beat[1]
        self._index()

    # ---- pré-cálculos -------------------------------------------------
    def _index(self):
        U = self.units
        notes = [u for u in U if u.kind == "note"]
        self.n_notes = len(notes)
        self.n_syl = len(notes)
        phrases = sorted({u.phrase for u in notes})
        self.n_phrases = len(phrases)
        self.phr = {}
        for p in phrases:
            ms = [u for u in notes if u.phrase == p]
            self.phr[p] = dict(units=ms, start=ms[0].start_q, end=ms[-1].start_q + ms[-1].len_q,
                               n_syl=len(ms), n_note=len(ms))
        self.meas = {}
        for u in notes:
            self.meas.setdefault(u.measure, []).append(u)

    def _prev_note_unit(self, i):
        return self.units[i - 1] if i > 0 else None

    def _next_note_unit(self, i):
        return self.units[i + 1] if i + 1 < len(self.units) else None

    # ---- blocos ---------------------------------------------------------
    def _syl(self, u: Optional[Unit], pos: str) -> tuple:
        if u is None:
            return XX, XX, XX, XX, XX
        if u.kind != "note":
            return str(len(u.phones)), "1", "1", XX, XX
        return str(len(u.phones)), "1", "1", "JPN", "1" if u.cont else "0"

    def _note(self, u: Optional[Unit], which: str, nb_prev: Optional[Unit], nb_next: Optional[Unit]):
        sc = self.sc
        if u is None:
            ab = rel = XX
            key = beat = tempo = XX
            ln_s = ln_96 = XX
        else:
            note = u.kind == "note"
            ab = midi_to_name(u.pitch) if note else XX
            rel = str((u.pitch - sc.key) % 12) if note else XX
            key = str(sc.key)
            beat = f"{sc.beat[0]}/{sc.beat[1]}"
            tempo = str(int(round(sc.tempo)))
            ln_s = str(int(round(u.len_q * self.spq * 100)))
            ln_96 = str(_q96(u.len_q))
        return ab, rel, key, beat, tempo, ln_s, ln_96

    def _E(self, i: int) -> str:
        u = self.units[i]
        sc = self.sc
        pu = self.units[i - 1] if i > 0 else None
        nu = self.units[i + 1] if i + 1 < len(self.units) else None
        ab, rel, key, beat, tempo, ln_s, ln_96 = self._note(u, "E", pu, nu)
        isn = u.kind == "note"
        pp = pu.pitch if (pu is not None and pu.kind == "note") else None
        np_ = nu.pitch if (nu is not None and nu.kind == "note") else None
        prev_delta = _delta(u.pitch, pp) if isn else XX     # (anterior - atual)
        next_delta = _delta(u.pitch, np_) if isn else XX
        # posição no compasso
        if isn:
            ms = self.meas[u.measure]
            k = ms.index(u)
            fw_mn, bw_mn = k + 1, len(ms) - k
            pos_q = u.start_q - u.measure * self.mlen
            fw_m96 = int(pos_q / self.mlen * 96 + 1e-6)
            bw_m96 = int(round((self.mlen - pos_q) / self.mlen * 96))
            fw_msec = int(round(pos_q * self.spq * 10))
            bw_msec = int(round((self.mlen - pos_q) * self.spq * 10))
            fw_mpct = int(pos_q / self.mlen * 100 + 1e-6)
            bw_mpct = 100 - fw_mpct
            P = self.phr[u.phrase]
            k = P["units"].index(u)
            fw_pn, bw_pn = k + 1, len(P["units"]) - k
            pq = u.start_q - P["start"]
            plen = P["end"] - P["start"]
            fw_p96 = _q96(pq)
            bw_p96 = _q96(P["end"] - u.start_q)
            fw_psec = int(round(pq * self.spq * 10))
            bw_psec = int(round((P["end"] - u.start_q) * self.spq * 10))
            fw_ppct = int(pq / plen * 100 + 1e-6)
            bw_ppct = 100 - fw_ppct
            prev_tie = "1" if u.cont else "0"
            next_tie = "1" if (nu is not None and nu.kind == "note" and nu.cont) else "0"
            # A escala de Dynamic do CeVIO é fff..pppp – não contém c/d: a marca
            # de cresc./decresc. fica fora do campo Dynamic (vai para a cauda).
            dyn = "n" if u.dynamic in ("c", "d") else u.dynamic
            dec_pct, cres_n = XX, XX
            if u.dynamic in ("c", "d"):
                a = i
                while a > 0 and self.units[a - 1].kind == "note" and self.units[a - 1].dynamic == u.dynamic:
                    a -= 1
                b = i
                while b + 1 < len(self.units) and self.units[b + 1].kind == "note" and self.units[b + 1].dynamic == u.dynamic:
                    b += 1
                if u.dynamic == "d":
                    # Bw-Pos-in_Decre_Percent: 100 no início da região, 0 no fim
                    dec_pct = str(int(round(100 * (b - i) / (b - a)))) if b > a else "100"
                else:
                    cres_n = str(i - a + 1)          # Fw-Pos-in_Cres_Note (em notas)
        else:
            fw_mn = bw_mn = fw_m96 = bw_m96 = fw_msec = bw_msec = fw_mpct = bw_mpct = XX
            fw_pn = bw_pn = fw_p96 = bw_p96 = fw_psec = bw_psec = fw_ppct = bw_ppct = XX
            prev_tie = next_tie = "0"
            dyn = XX
            dec_pct = cres_n = XX
        s = (f"/E:{ab}]{rel}^{key}={beat}~{tempo}!1@{ln_s}#{ln_96}+{XX}]"
             f"{fw_mn}${bw_mn}|{fw_msec}[{bw_msec}&{fw_m96}]{bw_m96}={fw_mpct}^{bw_mpct}~"
             f"{fw_pn}#{bw_pn}_{fw_psec};{bw_psec}${fw_p96}&{bw_p96}%{fw_ppct}[{bw_ppct}|"
             f"{prev_tie}]{next_tie}-{dyn}^"
             # cauda (ordem não comprovada): campos sem informação -> xx
             f"{XX}={XX}!{dec_pct}~{prev_delta}+{next_delta}!{XX}%{XX}#{XX}|{XX}|{XX}-{XX}"
             f"&{cres_n}&{XX}+{XX}~{XX}~{XX}^")
        return s

    def _DF(self, i: int, which: str) -> str:
        u = self.units[i + (-1 if which == "D" else 1)] if 0 <= i + (-1 if which == "D" else 1) < len(self.units) else None
        ab, rel, key, beat, tempo, ln_s, ln_96 = self._note(u, which, None, None)
        if which == "D":
            return f"/D:{ab}!{rel}#{key}${beat}%{tempo}|1&{ln_s};{ln_96}-{XX}"
        return f"/F:{ab}#{rel}#{key}-{beat}${tempo}$1+{ln_s}%{ln_96};{XX}"

    def _phrase(self, i: int, letter: str, off: int) -> str:
        u = self.units[i]
        if u.kind == "note":
            p = u.phrase + off
        else:   # pausa: ant. = última frase antes; atual = xx; seg. = próxima
            before = [x.phrase for x in self.units[:i] if x.kind == "note"]
            after = [x.phrase for x in self.units[i:] if x.kind == "note"]
            if off == -1:
                p = before[-1] if before else None
            elif off == 1:
                p = after[0] if after else None
            else:
                p = None
        if p is None or p not in self.phr:
            return f"/{letter}:{XX}_{XX}"
        P = self.phr[p]
        return f"/{letter}:{P['n_syl']}_{P['n_note']}"

    # ---- API -----------------------------------------------------------
    def labels(self) -> list:
        """Lista de (índice_da_unidade, string full-context) – um por fonema."""
        U = self.units
        flat = [(ui, p) for ui, u in enumerate(U) for p in u.phones]
        names = [p for _, p in flat]
        get = lambda k: names[k] if 0 <= k < len(names) else XX
        out = []
        for k, (ui, ph) in enumerate(flat):
            u = U[ui]
            cls = phone_class(ph)
            idx = sum(1 for kk in range(k) if flat[kk][0] == ui) + 1
            n = len(u.phones)
            head = (f"{cls}@{get(k-2)}^{get(k-1)}-{ph}+{get(k+1)}={get(k+2)}_00%00^00_00~00-{idx}!{n-idx+1}[{XX}${XX}]{XX}")
            pu = U[ui - 1] if ui > 0 else None
            nu = U[ui + 1] if ui + 1 < len(U) else None
            a = self._syl(pu, "A"); b = self._syl(u, "B"); c = self._syl(nu, "C")
            blk = (f"/A:{a[0]}-{a[1]}-{a[2]}@{a[3]}~{a[4]}"
                   f"/B:{b[0]}_{b[1]}_{b[2]}@{b[3]}|{b[4]}"
                   f"/C:{c[0]}+{c[1]}+{c[2]}@{c[3]}&{c[4]}")
            song = f"/J:{self.n_syl}~{self.n_notes}@{self.n_phrases}"
            out.append((ui, head + blk + self._DF(ui, "D") + self._E(ui) + self._DF(ui, "F")
                        + self._phrase(ui, "G", -1) + self._phrase(ui, "H", 0) + self._phrase(ui, "I", 1) + song))
        return out


def score_to_labels(score: Score, **kw) -> tuple:
    units = build_units(score, **kw)
    gen = LabelGenerator(score, units)
    return units, gen.labels()


# ---------------------------------------------------------------- tokenização (para o treino)
import re as _re
_BLOCK = _re.compile(r"(/[A-J]:)")
_DELIMS = "@^-+=_%~![]$|&;#"
_TOK = _re.compile(r"([" + _re.escape(_DELIMS) + r"])")


def tokenize_label(label: str) -> list:
    """label -> lista de (literal_anterior, valor). Mesma ordem/posições para todos os labels."""
    out = []
    parts = _BLOCK.split(label)           # ['head','/A:','blk',...]
    head, rest = parts[0], parts[1:]
    segs = [("", head)] + [(rest[i], rest[i + 1]) for i in range(0, len(rest), 2)]
    for marker, body in segs:
        body = _re.sub(r"(\d+)/(\d+)", lambda m: m.group(1) + "\x00" + m.group(2), body)   # protege beat "4/4"
        toks = _TOK.split(body)           # [v0, d1, v1, d2, v2 ...]
        lit = marker
        out.append((lit, toks[0].replace("\x00", "/")))
        for i in range(1, len(toks) - 1, 2):
            out.append((toks[i], toks[i + 1].replace("\x00", "/")))
    return out
