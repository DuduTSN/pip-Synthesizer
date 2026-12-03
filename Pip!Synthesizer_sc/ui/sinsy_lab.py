"""MusicXML + Sinsy labels a partir de notas do piano-roll.

Estrategia para pitch correcto:
- Um unico compasso longo (sem particoes / ties) -> Sinsy nao confunde pitch
- Duracoes reais (sem minimo artificial de 0.25)
- Sobreposicoes cortadas (monofonico)
- MusicXML minimo mas valido (pitch, duration, lyric)
- Flag -l j no Sinsy quando disponivel
- Unwrap automatico de .tsvoice (header CeVIO) antes de passar ao Sinsy
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

STEP_ALTER = [
    ("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0),
    ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0),
]


def _note_type(dur_div: int, divisions: int) -> str:
    if dur_div >= divisions * 4:
        return "whole"
    if dur_div >= divisions * 2:
        return "half"
    if dur_div >= divisions:
        return "quarter"
    if dur_div >= divisions // 2:
        return "eighth"
    if dur_div >= divisions // 4:
        return "16th"
    if dur_div >= divisions // 8:
        return "32nd"
    return "64th"


def _xml_escape(s: str) -> str:
    return (s.replace("&", "&amp;")
             .replace("<", "&lt;")
             .replace(">", "&gt;")
             .replace('"', "&quot;"))


def _build_events(notes, min_dur: float):
    """Sequencia monofonica (midi|None, duration_beats, lyric), sem overlaps."""
    ordered = sorted(notes, key=lambda n: (float(n.start), -float(n.length)))
    events = []
    cursor = 0.0

    for n in ordered:
        st = float(n.start)
        ln = max(min_dur, float(n.length))
        midi = int(getattr(n, "pitch", 60))
        ly = (getattr(n, "lyric", None) or "あ")
        ly = str(ly).strip().split()[0] if ly else "あ"

        if st > cursor + min_dur * 0.5:
            events.append((None, st - cursor, None))
            cursor = st
        elif st < cursor - min_dur * 0.5 and events:
            for j in range(len(events) - 1, -1, -1):
                if events[j][0] is not None:
                    pm, pd, pl = events[j]
                    events[j] = (pm, max(min_dur, pd - (cursor - st)), pl)
                    cursor = st
                    break

        events.append((midi, ln, ly))
        cursor = st + ln

    return events


def notes_to_musicxml(notes, tempo: float = 120.0, divisions: int = 480) -> str:
    """MusicXML partwise monofonico — um unico compasso (sem ties).

    start/length em unidades de seminima (quarter note).
    """
    min_dur = 1.0 / max(divisions, 1)

    if not notes:
        total_div = 4 * divisions
        note_lines = [
            f'      <note>\n'
            f'        <rest/>\n'
            f'        <duration>{total_div}</duration>\n'
            f'        <voice>1</voice>\n'
            f'        <type>whole</type>\n'
            f'      </note>'
        ]
        return _wrap_xml(tempo, divisions, total_div, note_lines)

    events = _build_events(notes, min_dur)
    total_beats = max(sum(e[1] for e in events), 0.25)
    total_div = max(1, int(round(total_beats * divisions)))

    note_lines = []
    used = 0
    for i, (midi, dur, lyric) in enumerate(events):
        if i < len(events) - 1:
            dur_div = max(1, int(round(dur * divisions)))
        else:
            dur_div = max(1, total_div - used)
        used += dur_div

        if midi is None:
            note_lines.append(
                f'      <note>\n'
                f'        <rest/>\n'
                f'        <duration>{dur_div}</duration>\n'
                f'        <voice>1</voice>\n'
                f'        <type>{_note_type(dur_div, divisions)}</type>\n'
                f'      </note>'
            )
            continue

        step, alter = STEP_ALTER[int(midi) % 12]
        octave = int(midi) // 12 - 1
        alter_s = f'\n          <alter>{alter}</alter>' if alter else ''
        ly = (lyric or "あ").strip().split()[0]

        note_lines.append(
            f'      <note>\n'
            f'        <pitch>\n'
            f'          <step>{step}</step>{alter_s}\n'
            f'          <octave>{octave}</octave>\n'
            f'        </pitch>\n'
            f'        <duration>{dur_div}</duration>\n'
            f'        <voice>1</voice>\n'
            f'        <type>{_note_type(dur_div, divisions)}</type>\n'
            f'        <lyric number="1"><syllabic>single</syllabic>'
            f'<text>{_xml_escape(ly)}</text></lyric>\n'
            f'      </note>'
        )

    if used < total_div:
        rest_div = total_div - used
        note_lines.append(
            f'      <note>\n'
            f'        <rest/>\n'
            f'        <duration>{rest_div}</duration>\n'
            f'        <voice>1</voice>\n'
            f'        <type>{_note_type(rest_div, divisions)}</type>\n'
            f'      </note>'
        )
        total_div = used + rest_div
    elif used > total_div:
        total_div = used

    return _wrap_xml(tempo, divisions, total_div, note_lines)


def _wrap_xml(tempo: float, divisions: int, total_div: int, note_lines: list) -> str:
    beats = max(1, int(round(total_div / float(divisions))))
    body = "\n".join(note_lines)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN"\n'
        '  "http://www.musicxml.org/dtds/partwise.dtd">\n'
        '<score-partwise version="3.1">\n'
        '  <part-list>\n'
        '    <score-part id="P1"><part-name>Voice</part-name></score-part>\n'
        '  </part-list>\n'
        '  <part id="P1">\n'
        '    <measure number="1">\n'
        '      <attributes>\n'
        f'        <divisions>{divisions}</divisions>\n'
        '        <key><fifths>0</fifths><mode>major</mode></key>\n'
        f'        <time><beats>{beats}</beats><beat-type>4</beat-type></time>\n'
        '        <clef><sign>G</sign><line>2</line></clef>\n'
        '      </attributes>\n'
        f'      <direction placement="above"><direction-type>'
        f'<metronome><beat-unit>quarter</beat-unit>'
        f'<per-minute>{int(round(tempo))}</per-minute></metronome>'
        f'</direction-type><sound tempo="{tempo:.4f}"/></direction>\n'
        f'{body}\n'
        '    </measure>\n'
        '  </part>\n'
        '</score-partwise>\n'
    )


def notes_to_sinsy_lab(notes, tempo: float) -> str:
    """Fallback minimal lab (sem binario Sinsy)."""
    if not notes:
        return "0 5000000 xx^xx-sil+xx=xx@xx_xx\n"
    ordered = sorted(notes, key=lambda n: n.start)
    spb = 60.0 / max(tempo, 1e-6)
    unit = 1e7
    items = []
    if ordered[0].start * spb > 0.05:
        items.append((0.0, ordered[0].start * spb, "pau"))
    cursor_t = 0.0
    for n in ordered:
        t0 = max(cursor_t, n.start * spb)
        t1 = max(t0 + 0.01, (n.start + max(0.05, n.length)) * spb)
        ly = (getattr(n, "lyric", None) or "a")
        ly = str(ly).strip().split()[0] if ly else "a"
        if t0 > cursor_t + 0.02:
            items.append((cursor_t, t0, "pau"))
        items.append((t0, t1, ly))
        cursor_t = t1
    items.append((items[-1][1], items[-1][1] + 0.15, "pau"))

    lines = []
    for i, (t0, t1, p) in enumerate(items):
        prev = items[i - 1][2] if i else "xx"
        nxt = items[i + 1][2] if i + 1 < len(items) else "xx"
        phone = "sil" if p in ("pau", "sil", "xx") else p
        prev_p = "sil" if prev in ("pau", "sil", "xx") else prev
        nxt_p = "sil" if nxt in ("pau", "sil", "xx") else nxt
        ctx = f"xx^{prev_p}-{phone}+{nxt_p}=xx@xx_xx"
        lines.append(f"{int(t0 * unit)} {int(t1 * unit)} {ctx}")
    return "\n".join(lines) + "\n"


def find_sinsy():
    here = Path(__file__).resolve().parent.parent
    win = os.name == "nt"
    if win:
        bins = [here / "vendor" / "sinsy" / "sinsy.exe", here / "bin" / "sinsy.exe"]
    else:
        bins = [
            here / "vendor" / "sinsy" / "sinsy",
            here / "vendor" / "sinsy" / "sinsy.linux",
            here / "bin" / "sinsy",
        ]
    dic = here / "vendor" / "sinsy" / "dic"
    for b in bins:
        if b.is_file():
            if win and b.suffix.lower() != ".exe":
                continue
            if dic.is_dir():
                return str(b), str(dic)
    w = shutil.which("sinsy.exe" if win else "sinsy")
    return (w, str(dic) if dic.is_dir() else None) if w else (None, None)


def synthesize_with_sinsy(notes, tempo: float, htsvoice: str, out_wav: str) -> bool:
    bin_path, dic = find_sinsy()
    if not bin_path or not dic:
        return False

    # Sinsy precisa de .htsvoice plain (sem header CeVIO de 4 bytes)
    voice = htsvoice
    tmp_dir = None
    try:
        raw_head = open(htsvoice, "rb").read(16)
        if (htsvoice.lower().endswith(".tsvoice")
                or (len(raw_head) >= 12 and raw_head[4:12].startswith(b"[GLOBAL]"))):
            data = open(htsvoice, "rb").read()
            if data[4:12].startswith(b"[GLOBAL]"):
                tmp_dir = tempfile.mkdtemp()
                voice = os.path.join(tmp_dir, "v.htsvoice")
                open(voice, "wb").write(data[4:])
    except Exception:
        pass

    xml_text = notes_to_musicxml(notes, tempo)
    try:
        with tempfile.TemporaryDirectory() as td:
            xml_path = os.path.join(td, "score.xml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(xml_text)
            try:
                with open("/tmp/last_sinsy_score.xml", "w", encoding="utf-8") as f:
                    f.write(xml_text)
            except Exception:
                pass

            cmd_base = [bin_path, "-x", dic, "-m", voice, "-o", out_wav]
            last_err = ""
            for extra in (["-l", "j"], []):
                try:
                    if os.path.isfile(out_wav):
                        os.remove(out_wav)
                except OSError:
                    pass
                r = subprocess.run(
                    cmd_base + extra + [xml_path],
                    capture_output=True, text=True, timeout=180,
                )
                last_err = (r.stderr or "") + "\n" + (r.stdout or "")
                if os.path.isfile(out_wav) and os.path.getsize(out_wav) > 44:
                    return True

            try:
                with open("/tmp/last_sinsy_err.txt", "w", encoding="utf-8") as f:
                    f.write(last_err)
            except Exception:
                pass
            return False
    finally:
        if tmp_dir:
            try:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass
