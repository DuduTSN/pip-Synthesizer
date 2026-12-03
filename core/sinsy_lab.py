"""MusicXML + Sinsy labels a partir de notas do piano-roll."""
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


def notes_to_musicxml(notes, tempo: float = 120.0, divisions: int = 240) -> str:
    """MusicXML partwise simples e valido (sem chords partidos)."""
    ordered = sorted(notes, key=lambda n: n.start)
    # quantize to beat grid; 1 unit of start/length = 1 quarter note
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN"',
        '  "http://www.musicxml.org/dtds/partwise.dtd">',
        '<score-partwise version="3.1">',
        '  <part-list>',
        '    <score-part id="P1"><part-name>Voice</part-name></score-part>',
        '  </part-list>',
        '  <part id="P1">',
    ]

    def note_xml(midi, dur_div, lyric, is_rest=False, tie=None):
        """tie: None | 'start' | 'stop' | 'continue'
        Só a 1ª parte de uma nota partida leva a letra — evita fonema duplicado.
        """
        if is_rest:
            return (
                f'      <note>\n'
                f'        <rest/>\n'
                f'        <duration>{dur_div}</duration>\n'
                f'        <voice>1</voice>\n'
                f'      </note>'
            )
        step, alter = STEP_ALTER[int(midi) % 12]
        octave = int(midi) // 12 - 1
        alter_s = f'        <alter>{alter}</alter>\n' if alter else ''
        tie_elem = ""
        tie_notations = ""
        if tie == "start":
            tie_elem = '        <tie type="start"/>\n'
            tie_notations = '        <notations><tied type="start"/></notations>\n'
        elif tie == "stop":
            tie_elem = '        <tie type="stop"/>\n'
            tie_notations = '        <notations><tied type="stop"/></notations>\n'
        elif tie == "continue":
            tie_elem = '        <tie type="stop"/>\n        <tie type="start"/>\n'
            tie_notations = (
                '        <notations><tied type="stop"/><tied type="start"/></notations>\n'
            )
        # letra só no ataque; peças de continuação NÃO repetem a sílaba
        lyric_xml = ""
        if lyric is not None and tie in (None, "start"):
            ly = (lyric or "あ").strip().split()[0]
            if ly:
                lyric_xml = (
                    f'        <lyric number="1"><syllabic>single</syllabic>'
                    f'<text>{ly}</text></lyric>\n'
                )
        return (
            f'      <note>\n'
            f'        <pitch>\n'
            f'          <step>{step}</step>\n'
            f'{alter_s}'
            f'          <octave>{octave}</octave>\n'
            f'        </pitch>\n'
            f'        <duration>{dur_div}</duration>\n'
            f'{tie_elem}'
            f'        <voice>1</voice>\n'
            f'{lyric_xml}'
            f'{tie_notations}'
            f'      </note>'
        )

    # build linear sequence of (midi or None for rest, duration_in_beats, lyric)
    events = []
    cursor = 0.0
    for n in ordered:
        st = float(n.start)
        if st > cursor + 0.01:
            events.append((None, st - cursor, None))
        events.append((int(getattr(n, "pitch", 60)), max(0.25, float(n.length)),
                       getattr(n, "lyric", None) or "あ"))
        cursor = st + max(0.25, float(n.length))

    # pack into 4/4 measures
    measure = 1
    beat_pos = 0.0
    lines.append(f'    <measure number="{measure}">')
    lines.append('      <attributes>')
    lines.append(f'        <divisions>{divisions}</divisions>')
    lines.append('        <key><fifths>0</fifths></key>')
    lines.append('        <time><beats>4</beats><beat-type>4</beat-type></time>')
    lines.append('        <clef><sign>G</sign><line>2</line></clef>')
    lines.append('      </attributes>')
    lines.append(f'      <direction placement="above"><direction-type>'
                 f'<metronome><beat-unit>quarter</beat-unit>'
                 f'<per-minute>{int(tempo)}</per-minute></metronome>'
                 f'</direction-type><sound tempo="{int(tempo)}"/></direction>')

    for midi, dur, lyric in events:
        remaining = dur
        parts = []  # (take, dur_div) para saber se a nota é partida
        # primeiro calcula as peças sem escrever
        tmp_beat = beat_pos
        tmp_rem = remaining
        while tmp_rem > 1e-6:
            space = 4.0 - tmp_beat
            if space < 1e-6:
                tmp_beat = 0.0
                space = 4.0
            take = min(tmp_rem, space)
            parts.append(take)
            tmp_beat = (tmp_beat + take) % 4.0
            if abs(tmp_beat) < 1e-9:
                tmp_beat = 0.0
            tmp_rem -= take

        n_parts = len(parts)
        for pi, take in enumerate(parts):
            space = 4.0 - beat_pos
            if space < 1e-6:
                lines.append('    </measure>')
                measure += 1
                beat_pos = 0.0
                lines.append(f'    <measure number="{measure}">')
                space = 4.0
            take = min(remaining, space)
            dur_div = max(1, int(round(take * divisions)))
            if midi is None:
                tie = None
            elif n_parts == 1:
                tie = None
            elif pi == 0:
                tie = "start"
            elif pi == n_parts - 1:
                tie = "stop"
            else:
                tie = "continue"
            lines.append(note_xml(
                midi or 60, dur_div, lyric,
                is_rest=(midi is None),
                tie=tie,
            ))
            beat_pos += take
            remaining -= take

    lines.append('    </measure>')
    lines.append('  </part>')
    lines.append('</score-partwise>')
    return "\n".join(lines) + "\n"


def notes_to_sinsy_lab(notes, tempo: float) -> str:
    """Fallback minimal lab (sem binario Sinsy)."""
    if not notes:
        return "0 5000000 xx^xx-sil+xx=xx@xx_xx\n"
    ordered = sorted(notes, key=lambda n: n.start)
    spb = 60.0 / max(tempo, 1e-6)
    unit = 1e7
    lines = []
    items = []
    if ordered[0].start * spb > 0.05:
        items.append((0.0, ordered[0].start * spb, "pau"))
    for n in ordered:
        t0 = n.start * spb
        t1 = (n.start + n.length) * spb
        ly = (getattr(n, "lyric", None) or "a")
        ly = ly.strip().split()[0] if ly else "a"
        items.append((t0, t1, ly))
    items.append((items[-1][1], items[-1][1] + 0.2, "pau"))
    for i, (t0, t1, p) in enumerate(items):
        prev = items[i - 1][2] if i else "xx"
        nxt = items[i + 1][2] if i + 1 < len(items) else "xx"
        ctx = f"xx^{prev}-{p}+{nxt}=xx@xx_xx"
        lines.append(f"{int(t0*unit)} {int(t1*unit)} {ctx}")
    return "\n".join(lines) + "\n"


def find_sinsy():
    here = Path(__file__).resolve().parent.parent
    win = os.name == "nt"
    if win:
        bins = [here / "vendor" / "sinsy" / "sinsy.exe", here / "bin" / "sinsy.exe"]
    else:
        bins = [here / "vendor" / "sinsy" / "sinsy", here / "vendor" / "sinsy" / "sinsy.linux", here / "bin" / "sinsy"]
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
    xml_text = notes_to_musicxml(notes, tempo)
    with tempfile.TemporaryDirectory() as td:
        xml_path = os.path.join(td, "score.xml")
        open(xml_path, "w", encoding="utf-8").write(xml_text)
        # copy xml for debug
        try:
            open("/tmp/last_sinsy_score.xml", "w", encoding="utf-8").write(xml_text)
        except Exception:
            pass
        cmd = [bin_path, "-x", dic, "-m", htsvoice, "-o", out_wav, xml_path]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if not (os.path.isfile(out_wav) and os.path.getsize(out_wav) > 44):
            try:
                open("/tmp/last_sinsy_err.txt", "w").write((r.stderr or "") + "\n" + (r.stdout or ""))
            except Exception:
                pass
            return False
        return True
