"""Importação de ficheiros .mid / .midi (Standard MIDI File), .ust (UTAU) e .ustx (OpenUtau) para um Project.

MIDI e UST não precisam de dependências extra. USTx usa PyYAML (já em requirements.txt).
As notas ficam em beats (semínimas), como no resto do programa.
Cada faixa é monofónica (uma voz): sobreposições são cortadas e acordes ficam só com a nota mais aguda.
"""
from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass, field

from core.i18n import tr
from core.project import TRACK_COLORS, Note, Project, Track

PITCH_MIN, PITCH_MAX = 24, 108  # limites do piano roll
MIN_LEN = 0.0625                # beats (1/16 de semínima)
IMPORT_EXTS = (".mid", ".midi", ".ust", ".ustx")


@dataclass
class ImportResult:
    project: Project
    notes: int = 0
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ utilitários
def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _fold_pitch(p: int) -> int:
    while p < PITCH_MIN:
        p += 12
    while p > PITCH_MAX:
        p -= 12
    return p


def _make_mono(notes: list[Note]) -> tuple[list[Note], int]:
    """Garante uma única voz: acordes ficam com a nota mais aguda e sobreposições são cortadas.
    Devolve (notas, quantas foram descartadas/alteradas)."""
    notes = sorted(notes, key=lambda n: (n.start, -n.pitch))
    out: list[Note] = []
    changed = 0
    for n in notes:
        if out and abs(out[-1].start - n.start) < 1e-6:
            changed += 1   # mesma posição: a mais aguda já ficou
            continue
        if out and out[-1].end > n.start + 1e-6:
            out[-1].length = n.start - out[-1].start
            changed += 1
            if out[-1].length < MIN_LEN:
                out.pop()
        out.append(n)
    return [n for n in out if n.length >= MIN_LEN * 0.5], changed


def _clean_lyric(s: str) -> str:
    s = s.strip().lstrip("/\\").strip()
    s = re.sub(r"[-~]+$", "", s).strip() or s
    return s.split()[0] if s.split() else ""


# ------------------------------------------------------------------------ MIDI
class _Reader:
    def __init__(self, data: bytes, pos: int = 0):
        self.d, self.p = data, pos

    def byte(self) -> int:
        if self.p >= len(self.d):
            raise ValueError(tr("Ficheiro MIDI incompleto."))
        b = self.d[self.p]
        self.p += 1
        return b

    def bytes(self, n: int) -> bytes:
        if self.p + n > len(self.d):
            raise ValueError(tr("Ficheiro MIDI incompleto."))
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def vlq(self) -> int:
        v = 0
        for _ in range(4):
            b = self.byte()
            v = (v << 7) | (b & 0x7F)
            if not b & 0x80:
                break
        return v


def _parse_midi_track(data: bytes):
    """Devolve (notas, tempos, assinaturas, nome, letras).
    notas: (canal, pitch, tick_ini, tick_fim); tempos: (tick, µs/semínima);
    assinaturas: (tick, num, den); letras: (tick, texto)."""
    r = _Reader(data)
    tick, status = 0, 0
    active: dict[tuple[int, int], int] = {}
    notes, tempos, sigs, lyrics, name = [], [], [], [], ""
    while r.p < len(data):
        tick += r.vlq()
        b = r.byte()
        if b == 0xFF:  # meta
            typ, ln = r.byte(), r.vlq()
            payload = r.bytes(ln)
            if typ == 0x03 and not name:
                name = _decode(payload).strip()
            elif typ in (0x05, 0x01) and payload:
                if typ == 0x05:
                    lyrics.append((tick, _decode(payload)))
            elif typ == 0x51 and ln == 3:
                tempos.append((tick, int.from_bytes(payload, "big")))
            elif typ == 0x58 and ln >= 2:
                sigs.append((tick, payload[0], 2 ** payload[1]))
            elif typ == 0x2F:
                break
            continue
        if b in (0xF0, 0xF7):  # sysex
            r.bytes(r.vlq())
            continue
        if b & 0x80:
            status = b
            first = r.byte()
        else:  # running status
            first = b
        kind, ch = status & 0xF0, status & 0x0F
        if kind in (0xC0, 0xD0):
            continue
        second = r.byte()
        if kind == 0x90 and second > 0:
            key = (ch, first)
            if key in active:  # nota repetida sem note_off: fecha a anterior
                notes.append((ch, first, active.pop(key), tick))
            active[key] = tick
        elif kind == 0x80 or (kind == 0x90 and second == 0):
            st = active.pop((ch, first), None)
            if st is not None:
                notes.append((ch, first, st, tick))
    for (ch, pitch), st in active.items():  # notas por fechar
        notes.append((ch, pitch, st, tick))
    return notes, tempos, sigs, name, lyrics


def import_midi(path: str) -> ImportResult:
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"RIFF" and data[8:12] == b"RMID":  # RMID: MIDI dentro de RIFF
        i = data.find(b"MThd")
        data = data[i:] if i >= 0 else data
    if data[:4] != b"MThd":
        raise ValueError(tr("Não é um ficheiro MIDI válido."))
    _hlen = struct.unpack(">I", data[4:8])[0]
    _fmt, ntracks, division = struct.unpack(">HHH", data[8:14])
    if division & 0x8000:
        raise ValueError(tr("MIDI com tempo SMPTE não é suportado."))
    tpb = division
    pos = 8 + _hlen
    warnings: list[str] = []
    raw_tracks = []
    for _ in range(ntracks):
        if data[pos:pos + 4] != b"MTrk":
            break
        ln = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        raw_tracks.append(_parse_midi_track(data[pos + 8:pos + 8 + ln]))
        pos += 8 + ln

    tempos = sorted(t for rt in raw_tracks for t in rt[1])
    sigs = sorted(s for rt in raw_tracks for s in rt[2])
    bpm = 60_000_000 / tempos[0][1] if tempos else 120.0
    if len({t[1] for t in tempos}) > 1:
        warnings.append(tr("O MIDI tem mudanças de tempo; só o primeiro tempo é usado."))
    bpb = 4
    if sigs:
        _, num, den = sigs[0]
        bpb = max(1, min(16, round(num * 4 / den)))

    proj = Project(name=os.path.splitext(os.path.basename(path))[0], tempo=round(bpm, 2), beats_per_bar=bpb)
    proj.tracks = []
    total, mono_fix, drums, out_of_range = 0, 0, 0, 0
    for notes, _t, _s, name, lyrics in raw_tracks:
        by_ch: dict[int, list] = {}
        for ch, pitch, a, b in notes:
            if ch == 9:  # canal 10 = percussão, não cantável
                drums += 1
                continue
            by_ch.setdefault(ch, []).append((pitch, a, b))
        for ch, items in sorted(by_ch.items()):
            ns = []
            for pitch, a, b in items:
                if pitch < PITCH_MIN or pitch > PITCH_MAX:
                    out_of_range += 1
                    pitch = _fold_pitch(pitch)
                ns.append(Note(a / tpb, max(MIN_LEN, (b - a) / tpb), pitch, "a"))
            ns.sort(key=lambda n: n.start)
            # letras (karaoke): a cada letra, a primeira nota que começa nesse tick ou depois
            if lyrics:
                lyr = sorted(lyrics)
                j = 0
                for n in ns:
                    while j < len(lyr) and lyr[j][0] / tpb < n.start - 1e-6:
                        j += 1
                    if j < len(lyr):
                        w = _clean_lyric(lyr[j][1])
                        if w:
                            n.lyric = w
                        j += 1
            ns, fixed = _make_mono(ns)
            mono_fix += fixed
            if not ns:
                continue
            i = len(proj.tracks)
            label = name or tr("Faixa {n}", n=i + 1)
            if len(by_ch) > 1:
                label += f" (ch {ch + 1})"
            proj.tracks.append(Track(name=label, color=TRACK_COLORS[i % len(TRACK_COLORS)], notes=ns))
            total += len(ns)
    if not proj.tracks:
        raise ValueError(tr("O MIDI não tem notas utilizáveis."))
    if mono_fix:
        warnings.append(tr("{n} notas sobrepostas/acordes foram simplificados (cada faixa é uma só voz).", n=mono_fix))
    if drums:
        warnings.append(tr("O canal de percussão (10) foi ignorado."))
    if out_of_range:
        warnings.append(tr("{n} notas fora do alcance foram movidas de oitava.", n=out_of_range))
    return ImportResult(proj, total, warnings)


# ------------------------------------------------------------------------- UST
def import_ust(path: str) -> ImportResult:
    with open(path, "rb") as f:
        text = _decode(f.read())
    sections: list[tuple[str, dict]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            sections.append((m.group(1), {}))
        elif "=" in line and sections:
            k, v = line.split("=", 1)
            sections[-1][1][k.strip()] = v.strip()
    if not any(n.upper().startswith("#SETTING") or re.fullmatch(r"#\d+", n) for n, _ in sections):
        raise ValueError(tr("Não é um ficheiro UST válido."))

    def num(v, default):
        try:
            return float(str(v).replace(",", "."))
        except (TypeError, ValueError):
            return default

    tempo, has_setting_tempo = 120.0, False
    for name, kv in sections:
        if name.upper() == "#SETTING" and "Tempo" in kv:
            tempo, has_setting_tempo = num(kv["Tempo"], 120.0), True
    warnings: list[str] = []
    pos, notes, tempo_set, cur, warped = 0.0, [], False, tempo, False
    for name, kv in sections:
        if not re.fullmatch(r"#\d+", name):  # ignora #SETTING, #PREV, #NEXT, #INSERT, #DELETE, #TRACKEND
            continue
        length = int(num(kv.get("Length"), 0))
        if length <= 0:
            continue
        t = num(kv.get("Tempo"), 0) if "Tempo" in kv else 0
        if t > 0:
            if not tempo_set and not has_setting_tempo:   # tempo do 1.º evento só se o #SETTING não o tiver
                tempo = cur = t
            else:
                cur = t   # mudança de andamento: vale daqui para a frente
            tempo_set = True
        # o projeto tem um só andamento: as posições passam para «beats» desse andamento, de modo a manter
        # a duração real (em segundos) de cada nota quando o UST muda de andamento
        scale = tempo / cur
        warped = warped or abs(scale - 1.0) > 1e-6
        beats = length / 480.0 * scale
        lyric = kv.get("Lyric", "a")
        pitch = int(num(kv.get("NoteNum"), 60))
        if lyric.upper() != "R" and lyric != "" and not lyric.lower().startswith("rest"):
            if lyric.startswith("?"):  # UTAU antigo: «?» = nota sem alias, só vogal
                lyric = lyric[1:] or "a"
            notes.append(Note(pos, max(MIN_LEN, beats), _fold_pitch(pitch), lyric))
        pos += beats
    if warped:
        warnings.append(tr("O UST tem mudanças de andamento: as notas foram ajustadas ao andamento inicial "
                           "({t} BPM) mantendo a duração real.", t=f"{tempo:g}"))
    if not notes:
        raise ValueError(tr("O UST não tem notas."))
    ns, fixed = _make_mono(notes)
    if fixed:
        warnings.append(tr("{n} notas sobrepostas/acordes foram simplificados (cada faixa é uma só voz).", n=fixed))
    proj = Project(name=os.path.splitext(os.path.basename(path))[0], tempo=round(tempo, 2))
    proj.tracks = [Track(name=proj.name, color=TRACK_COLORS[0], notes=ns)]
    return ImportResult(proj, len(ns), warnings)


# ------------------------------------------------------------------------ USTX (OpenUtau)
TICKS_PER_BEAT_USTX = 480
_SMALL_KANA = str.maketrans("", "", "ぁぃぅぇぉゃゅょァィゥェォャュョ")
_CONT_LYRICS = {"+", "+~", "+-", "+*"}


def _clean_ustx_lyric(s: str) -> str:
    s = str(s).strip()
    if not s:
        return "a"
    # «ふぅ» → «ふ»: o romaji do pip só conhece a sílaba principal
    if len(s) > 1 and (s[0] in "ぁぃぅぇぉゃゅょ" or s.endswith(tuple("ぁぃぅぇぉ"))):
        base = s.translate(_SMALL_KANA)
        if base:
            return base
    return s


def import_ustx(path: str) -> ImportResult:
    """Importa um projeto OpenUtau (.ustx → YAML).

    Converte: tempo, compasso, faixas (nome, cantor, pan/mute/solo) e notas
    (posição, duração, altura, letra). Não converte curvas de pitch, vibrato nem expressões.
    Letras «+» / «+~» (prolongar a vogal anterior) são fundidas na nota anterior quando
    são contíguas e têm a mesma altura; caso contrário viram uma nota com a vogal.
    """
    try:
        import yaml
    except ImportError as e:
        raise ValueError(tr("Falta o PyYAML para importar .ustx. Instale com: pip install pyyaml")) from e

    with open(path, "r", encoding="utf-8") as f:
        d = yaml.safe_load(f)
    if not isinstance(d, dict):
        raise ValueError(tr("Não é um ficheiro USTx válido."))

    warnings: list[str] = []
    tempos = d.get("tempos") or [{"bpm": d.get("bpm", 120)}]
    bpm = float(tempos[0].get("bpm", 120)) if tempos else 120.0
    if len(tempos) > 1:
        warnings.append(tr("O USTx tem {n} mudanças de tempo; só o primeiro tempo é usado.", n=len(tempos)))

    bpb = int(d.get("beat_per_bar", 4) or 4)
    bpb = max(1, min(16, bpb))

    name = str(d.get("name") or os.path.splitext(os.path.basename(path))[0])
    proj = Project(name=name, tempo=round(bpm, 2), beats_per_bar=bpb)
    proj.tracks = []

    for i, t in enumerate(d.get("tracks") or []):
        pan_raw = t.get("pan", 0)
        try:
            pan = max(-1.0, min(1.0, float(pan_raw) / 100.0))
        except (TypeError, ValueError):
            pan = 0.0
        proj.tracks.append(Track(
            name=str(t.get("track_name") or tr("Faixa {n}", n=i + 1)),
            singer_name=str(t.get("singer") or ""),
            singer_path="",
            color=TRACK_COLORS[i % len(TRACK_COLORS)],
            volume=1.0,
            pan=pan,
            mute=bool(t.get("mute", False)),
            solo=bool(t.get("solo", False)),
        ))
    if not proj.tracks:
        proj.tracks = [Track(name=tr("Faixa 1"))]

    # Agrupa notas por track_no
    raw: dict[int, list[tuple[float, float, int, str]]] = {}
    for part in d.get("voice_parts") or []:
        ti = int(part.get("track_no", 0))
        off = int(part.get("position", 0))
        for n in part.get("notes") or []:
            try:
                start = (off + int(n["position"])) / TICKS_PER_BEAT_USTX
                length = int(n["duration"]) / TICKS_PER_BEAT_USTX
                tone = int(n["tone"])
                lyric = str(n.get("lyric", "a"))
            except (KeyError, TypeError, ValueError):
                continue
            raw.setdefault(ti, []).append((start, length, tone, lyric))

    from core.phonemizers import vowel_of  # import local para evitar ciclo se algum dia houver

    total = 0
    merged = 0
    for ti, notes in raw.items():
        if ti >= len(proj.tracks):
            # faixa extra no voice_parts: cria uma faixa genérica
            while len(proj.tracks) <= ti:
                i = len(proj.tracks)
                proj.tracks.append(Track(
                    name=tr("Faixa {n}", n=i + 1),
                    color=TRACK_COLORS[i % len(TRACK_COLORS)],
                ))
        out: list[Note] = []
        for start, length, tone, lyric in sorted(notes, key=lambda x: x[0]):
            lyric_s = lyric.strip()
            if lyric_s in _CONT_LYRICS:
                prev = out[-1] if out else None
                if prev and abs(prev.end - start) < 1e-6 and prev.pitch == tone:
                    prev.length += length
                    merged += 1
                    continue
                # prolongamento sem nota anterior ligada: usa a vogal da nota anterior (ou «a»)
                v = vowel_of(prev.lyric) if prev else "a"
                lyric_s = v if v in ("a", "i", "u", "e", "o", "n") else "a"
            pitch = _fold_pitch(tone)
            out.append(Note(start, max(MIN_LEN, length), pitch, _clean_ustx_lyric(lyric_s)))
        ns, fixed = _make_mono(out)
        if fixed:
            warnings.append(tr("{n} notas sobrepostas/acordes foram simplificados (cada faixa é uma só voz).", n=fixed))
        proj.tracks[ti].notes = ns
        total += len(ns)

    if merged:
        warnings.append(tr("{n} notas «+» (prolongamento) foram fundidas na nota anterior.", n=merged))
    if total == 0:
        raise ValueError(tr("O USTx não tem notas utilizáveis."))
    return ImportResult(proj, total, warnings)


def import_file(path: str) -> ImportResult:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".mid", ".midi"):
        return import_midi(path)
    if ext == ".ust":
        return import_ust(path)
    if ext == ".ustx":
        return import_ustx(path)
    raise ValueError(tr("Formato não suportado: {ext}", ext=ext or "?"))
