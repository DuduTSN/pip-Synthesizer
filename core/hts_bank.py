"""Motor HTS para .htsvoice / .tsvoice — Sinsy quando possivel, senao hts_engine."""
from __future__ import annotations

import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from core.synth import SR
from core.sinsy_lab import notes_to_sinsy_lab, synthesize_with_sinsy, find_sinsy

DATA_DIR = os.path.join(os.path.expanduser("~"), ".pip_synth", "hts_cache")


def find_hts_engine() -> str | None:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    win = os.name == "nt"
    candidates = []
    if win:
        candidates += [
            os.path.join(here, "bin", "hts_engine.exe"),
            os.path.expanduser("~/.local/bin/hts_engine.exe"),
            os.path.expanduser(r"~\AppData\Local\hts_engine\hts_engine.exe"),
            shutil.which("hts_engine.exe") or "",
        ]
        for user in (os.environ.get("USERNAME"), os.environ.get("USER")):
            if user:
                candidates.append(fr"C:\msys64\home\{user}\.local\bin\hts_engine.exe")
                candidates.append(fr"C:\msys2\home\{user}\.local\bin\hts_engine.exe")
    else:
        candidates += [
            os.path.join(here, "bin", "hts_engine"),
            os.path.join(here, "bin", "hts_engine.linux"),
            os.path.expanduser("~/.local/bin/hts_engine"),
            shutil.which("hts_engine") or "",
        ]
    for c in candidates:
        if not c or not os.path.isfile(c):
            continue
        # Never run Linux ELF on Windows (WinError 193)
        if win and not c.lower().endswith(".exe"):
            continue
        if win or os.access(c, os.X_OK):
            return c
    return None


def is_tsvoice(path: str) -> bool:
    return path.lower().endswith(".tsvoice") and os.path.isfile(path)


def is_htsvoice(path: str) -> bool:
    return path.lower().endswith(".htsvoice") and os.path.isfile(path)


def is_hts_bank(path: str) -> bool:
    return is_tsvoice(path) or is_htsvoice(path)


def _import_tsvoice():
    try:
        from tsvoice_devkit.voice import TSVoice
        return TSVoice
    except ImportError:
        import sys
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        vendor = os.path.join(root, "vendor")
        if vendor not in sys.path:
            sys.path.insert(0, vendor)
        from tsvoice_devkit.voice import TSVoice
        return TSVoice


def read_meta(path: str) -> dict:
    name = Path(path).stem
    comment = ""
    try:
        raw = open(path, "rb").read(4096)
        # CeVIO tsvoice: uint32 + [GLOBAL]
        if path.lower().endswith(".tsvoice") and raw[4:12].startswith(b"[GLOBAL]"):
            text = raw[4:].decode("utf-8", errors="replace")
        elif raw[:8].startswith(b"[GLOBAL]"):
            text = raw.decode("utf-8", errors="replace")
        else:
            # encrypted TSVoice or other
            try:
                TSVoice = _import_tsvoice()
                v = TSVoice.load(path)
                comment = v.header.global_params.get("COMMENT", "")
                name = comment or name
                return {"name": name, "author": "HTS", "description": comment or "HTS", "hts": True}
            except Exception:
                text = raw.decode("utf-8", errors="replace")
        for line in text.splitlines():
            if line.startswith("COMMENT:"):
                comment = line.split(":", 1)[1].strip()
                name = comment or name
                break
            if line.startswith("FULLCONTEXT_FORMAT:"):
                comment = (comment + " " + line.split(":", 1)[1].strip()).strip()
    except Exception:
        pass
    return {"name": name, "author": "HTS", "description": comment or "HTS parametric voice", "hts": True}


def _is_plain_htsvoice_bytes(data: bytes) -> bool:
    return data.lstrip()[:8].startswith(b"[GLOBAL]")


def _unwrap_cevio_tsvoice(path: str, out_path: str) -> str:
    """CeVIO: uint32 LE header_size + raw htsvoice bytes."""
    data = open(path, "rb").read()
    if len(data) > 8 and data[4:12].startswith(b"[GLOBAL]"):
        open(out_path, "wb").write(data[4:])
        return out_path
    open(out_path, "wb").write(data)
    return out_path


def _strip_to_mgc_lf0(src_path: str, out_path: str) -> str:
    """
    Converte voice 3/4-stream (MGC,LF0,BAP/LPF,VIB) para 2-stream MGC+LF0
    que o hts_engine standard consegue carregar.
    """
    data = open(src_path, "rb").read()
    if not _is_plain_htsvoice_bytes(data):
        raise RuntimeError("Nao e htsvoice texto plain")
    # parse header
    sep = b"[DATA]\n"
    idx = data.find(sep)
    if idx < 0:
        sep = b"[DATA]\r\n"
        idx = data.find(sep)
    if idx < 0:
        raise RuntimeError("Sem secao [DATA]")
    header = data[:idx].decode("utf-8", errors="replace")
    payload = data[idx + len(sep):]

    positions = {}
    for line in header.splitlines():
        if ":" in line and not line.startswith("["):
            # STREAM_WIN[MGC]:a-b,c-d
            if line.startswith("DURATION_") or line.startswith("STREAM_"):
                key, rest = line.split(":", 1)
                ranges = []
                for part in rest.split(","):
                    part = part.strip()
                    if "-" in part:
                        a, b = part.split("-", 1)
                        ranges.append((int(a), int(b)))
                if ranges:
                    positions[key] = ranges

    def get_blob(key: str) -> bytes:
        ranges = positions.get(key, [])
        parts = []
        for a, b in ranges:
            parts.append(payload[a : b + 1])
        return b"".join(parts)

    def get_win_parts(key: str) -> list[bytes]:
        ranges = positions.get(key, [])
        return [payload[a : b + 1] for a, b in ranges]

    # rebuild 2-stream
    sections = []
    for key in ("DURATION_PDF", "DURATION_TREE"):
        if key in positions:
            sections.append((key, get_blob(key)))
    for s in ("MGC", "LF0"):
        wins = get_win_parts(f"STREAM_WIN[{s}]")
        if wins:
            for w in wins:
                sections.append((f"STREAM_WIN[{s}]", w))
        elif f"STREAM_WIN[{s}]" in positions:
            sections.append((f"STREAM_WIN[{s}]", get_blob(f"STREAM_WIN[{s}]")))
    for s in ("MGC", "LF0"):
        sections.append((f"STREAM_PDF[{s}]", get_blob(f"STREAM_PDF[{s}]")))
        sections.append((f"STREAM_TREE[{s}]", get_blob(f"STREAM_TREE[{s}]")))
    # optional GV
    for s in ("MGC", "LF0"):
        for kind in ("GV_PDF", "GV_TREE"):
            k = f"{kind}[{s}]"
            if k in positions:
                sections.append((k, get_blob(k)))

    offset = 0
    pos_lines = []
    blobs = []
    i = 0
    while i < len(sections):
        name = sections[i][0]
        ranges = []
        while i < len(sections) and sections[i][0] == name:
            blob = sections[i][1]
            start, end = offset, offset + len(blob) - 1
            ranges.append(f"{start}-{end}")
            blobs.append(blob)
            offset = end + 1
            i += 1
        pos_lines.append(f"{name}:" + ",".join(ranges))

    # preserve alpha from original if present
    alpha = "0.55"
    for line in header.splitlines():
        if line.startswith("OPTION[MGC]:") and "ALPHA=" in line:
            alpha = line.split("ALPHA=")[1].split(",")[0].split()[0]
            break

    lines = [
        "[GLOBAL]",
        "HTS_VOICE_VERSION:1.0",
        "SAMPLING_FREQUENCY:48000",
        "FRAME_PERIOD:240",
        "NUM_STATES:5",
        "NUM_STREAMS:2",
        "STREAM_TYPE:MGC,LF0",
        "FULLCONTEXT_FORMAT:HTS_SVSS_JP",
        "FULLCONTEXT_VERSION:1.0",
        "COMMENT:stripped-2stream",
        "[STREAM]",
        "VECTOR_LENGTH[MGC]:50",
        "VECTOR_LENGTH[LF0]:1",
        "IS_MSD[MGC]:0",
        "IS_MSD[LF0]:1",
        "NUM_WINDOWS[MGC]:3",
        "NUM_WINDOWS[LF0]:3",
        f"OPTION[MGC]:GAMMA=0,LN_GAIN=1,ALPHA={alpha}",
        "OPTION[LF0]:",
        "[POSITION]",
        *pos_lines,
        "[DATA]",
        "",
    ]
    Path(out_path).write_bytes("\n".join(lines).encode("utf-8") + b"".join(blobs))
    return out_path


def _export_encrypted_tsvoice(src_path: str, out_path: str) -> None:
    """TSVoice encriptado (f803 style) → 2-stream plain."""
    TSVoice = _import_tsvoice()
    v = TSVoice.load(src_path)

    def get(name: str) -> bytes:
        return v.streams[name]

    def split_win(data: bytes) -> list:
        if len(data) >= 36:
            return [data[0:6], data[6:21], data[21:36]]
        return [data]

    sections = []
    sections.append(("DURATION_PDF", get("DURATION_PDF")))
    sections.append(("DURATION_TREE", get("DURATION_TREE")))
    for s in ("MGC", "LF0"):
        for p in split_win(get(f"STREAM_WIN[{s}]")):
            sections.append((f"STREAM_WIN[{s}]", p))
    for s in ("MGC", "LF0"):
        sections.append((f"STREAM_PDF[{s}]", get(f"STREAM_PDF[{s}]")))
    for s in ("MGC", "LF0"):
        sections.append((f"STREAM_TREE[{s}]", get(f"STREAM_TREE[{s}]")))

    offset = 0
    pos_lines = []
    blobs = []
    i = 0
    while i < len(sections):
        name = sections[i][0]
        ranges = []
        while i < len(sections) and sections[i][0] == name:
            data = sections[i][1]
            start, end = offset, offset + len(data) - 1
            ranges.append(f"{start}-{end}")
            blobs.append(data)
            offset = end + 1
            i += 1
        pos_lines.append(f"{name}:" + ",".join(ranges))

    lines = [
        "[GLOBAL]",
        "HTS_VOICE_VERSION:1.0",
        "SAMPLING_FREQUENCY:48000",
        "FRAME_PERIOD:240",
        "NUM_STATES:5",
        "NUM_STREAMS:2",
        "STREAM_TYPE:MGC,LF0",
        "FULLCONTEXT_FORMAT:HTS_SVSS",
        "FULLCONTEXT_VERSION:1.0",
        f"COMMENT:{v.header.global_params.get('COMMENT', 'hts')}",
        "[STREAM]",
        "VECTOR_LENGTH[MGC]:50",
        "VECTOR_LENGTH[LF0]:1",
        "IS_MSD[MGC]:0",
        "IS_MSD[LF0]:1",
        "NUM_WINDOWS[MGC]:3",
        "NUM_WINDOWS[LF0]:3",
        "OPTION[MGC]:GAMMA=0,LN_GAIN=1,ALPHA=0.55",
        "OPTION[LF0]:",
        "[POSITION]",
        *pos_lines,
        "[DATA]",
        "",
    ]
    Path(out_path).write_bytes("\n".join(lines).encode("utf-8") + b"".join(blobs))


def _ensure_engine_voice(path: str) -> str:
    """Devolve caminho de .htsvoice que o hts_engine / Sinsy conseguem abrir."""
    os.makedirs(DATA_DIR, exist_ok=True)
    key = hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:16]
    data = open(path, "rb").read(16)

    # 1) Plain .htsvoice
    if path.lower().endswith(".htsvoice") and _is_plain_htsvoice_bytes(open(path, "rb").read(64)):
        # Prefer original for Sinsy (3-stream NIT); keep stripped cache for hts_engine
        return path

    # 2) CeVIO tsvoice (uint32 + plain)
    if path.lower().endswith(".tsvoice") and len(data) >= 8:
        full = open(path, "rb").read(12)
        if full[4:12].startswith(b"[GLOBAL]"):
            cached = os.path.join(DATA_DIR, f"{key}_cevio.htsvoice")
            if not (os.path.isfile(cached) and os.path.getmtime(cached) >= os.path.getmtime(path)):
                _unwrap_cevio_tsvoice(path, cached)
            return cached

    # 3) Encrypted TSVoice
    cached = os.path.join(DATA_DIR, f"{key}_engine.htsvoice")
    if os.path.isfile(cached) and os.path.getmtime(cached) >= os.path.getmtime(path):
        return cached
    try:
        _export_encrypted_tsvoice(path, cached)
        return cached
    except Exception as e:
        raise RuntimeError(f"Nao foi possivel preparar voice HTS: {e}") from e


def _ensure_stripped(path: str) -> str:
    """Versao 2-stream para hts_engine (quando o original tem BAP/VIB/LPF)."""
    os.makedirs(DATA_DIR, exist_ok=True)
    key = hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:16]
    cached = os.path.join(DATA_DIR, f"{key}_2stream.htsvoice")
    if os.path.isfile(cached) and os.path.getmtime(cached) >= os.path.getmtime(path):
        return cached
    try:
        _strip_to_mgc_lf0(path, cached)
        return cached
    except Exception:
        return path


class HTSBank:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.htsvoice_path = _ensure_engine_voice(self.path)
        meta = read_meta(self.path)
        self.name = meta["name"]
        self.author = meta["author"]
        self.description = meta["description"]
        self._engine = find_hts_engine()
        self._ok = None
        self._n_streams = self._detect_streams()

    def _detect_streams(self) -> int:
        try:
            head = open(self.htsvoice_path, "rb").read(800).decode("utf-8", errors="replace")
            for line in head.splitlines():
                if line.startswith("NUM_STREAMS:"):
                    return int(line.split(":")[1].strip())
        except Exception:
            pass
        return 0

    @property
    def hts_engine(self):
        return self._engine

    def engine_voice_for_hts_engine(self) -> str:
        """Path seguro para hts_engine (2 streams se preciso)."""
        if self._n_streams and self._n_streams > 2:
            return _ensure_stripped(self.htsvoice_path)
        # NIT 3-stream LPF: strip also
        try:
            head = open(self.htsvoice_path, "rb").read(400).decode("utf-8", errors="replace")
            if "STREAM_TYPE:MGC,LF0,LPF" in head or "STREAM_TYPE:MGC,LF0,BAP" in head:
                return _ensure_stripped(self.htsvoice_path)
        except Exception:
            pass
        return self.htsvoice_path

    def check_compatible(self):
        if self._ok is not None:
            return self._ok
        # Sinsy alone is enough for NIT-style
        sbin, dic = find_sinsy()
        if sbin and dic and self._n_streams in (0, 2, 3):
            self._ok = (True, "Sinsy disponivel")
            return self._ok
        eng = self._engine
        if not eng:
            self._ok = (False, "hts_engine.exe nao encontrado.\nCopia o que compilaste no MSYS2:\n  C:\\msys64\\home\\<user>\\.local\\bin\\hts_engine.exe\npara:\n  pip_synth\\bin\\hts_engine.exe")
            return self._ok
        voice = self.engine_voice_for_hts_engine()
        lab = "0 5000000 xx^xx-sil+xx=xx\n5000000 10000000 xx^sil-a+xx=xx\n10000000 15000000 xx^a-sil+xx=xx\n"
        with tempfile.TemporaryDirectory() as td:
            lab_path = os.path.join(td, "t.lab")
            wav_path = os.path.join(td, "t.wav")
            open(lab_path, "w").write(lab)
            r = subprocess.run([eng, "-m", voice, "-ow", wav_path, lab_path],
                               capture_output=True, text=True, timeout=60)
            ok = r.returncode == 0 and os.path.isfile(wav_path) and os.path.getsize(wav_path) > 44
            self._ok = (ok, "OK" if ok else (r.stderr or r.stdout or "falha")[:400])
        return self._ok


def _notes_to_lab(notes, tempo: float) -> str:
    return notes_to_sinsy_lab(notes, tempo)


def synthesize_lab(bank: HTSBank, lab_text: str, half_tones: float = 0.0) -> np.ndarray:
    eng = bank.hts_engine
    if not eng:
        raise RuntimeError("hts_engine.exe nao encontrado. Coloca-o em pip_synth\\bin\\hts_engine.exe (build MSYS2, nao o binario Linux).")
    voice = bank.engine_voice_for_hts_engine()
    with tempfile.TemporaryDirectory() as td:
        lab_path = os.path.join(td, "in.lab")
        wav_path = os.path.join(td, "out.wav")
        open(lab_path, "w", encoding="utf-8").write(lab_text)
        cmd = [eng, "-m", voice, "-ow", wav_path, "-vp"]
        if abs(half_tones) > 0.01:
            cmd += ["-fm", str(half_tones)]
        cmd.append(lab_path)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if not os.path.isfile(wav_path) or os.path.getsize(wav_path) < 44:
            raise RuntimeError(f"hts_engine falhou:\n{r.stderr or r.stdout}")
        try:
            import soundfile as sf
            audio, sr = sf.read(wav_path, dtype="float32")
        except Exception:
            import wave
            with wave.open(wav_path, "rb") as w:
                sr = w.getframerate()
                audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        if getattr(audio, "ndim", 1) > 1:
            audio = audio.mean(axis=1)
        if sr != SR:
            n = int(len(audio) * SR / sr)
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        audio = np.asarray(audio, dtype=np.float32)
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 1e-6:
            audio = audio * (0.85 / peak)
        return audio


def render_notes(bank: HTSBank, notes, tempo, opts, progress=None, pitch=None, cancel=None,
                 from_sec=0.0, skip_earlier=True, collect=True):
    from core.diffsinger import Cancelled
    if not notes:
        return np.zeros(0, dtype=np.float32), set()
    if progress:
        progress(0, 1)
    if cancel is not None and cancel.is_set():
        raise Cancelled()

    audio = None
    # 1) Sinsy com o voice original (melhor qualidade em NIT / SVSS_JP 3-stream)
    sbin, dic = find_sinsy()
    if sbin and dic:
        with tempfile.TemporaryDirectory() as td:
            outw = os.path.join(td, "s.wav")
            try:
                if synthesize_with_sinsy(notes, float(tempo), bank.htsvoice_path, outw):
                    try:
                        import soundfile as sf
                        audio, sr = sf.read(outw, dtype="float32")
                    except Exception:
                        import wave
                        with wave.open(outw, "rb") as w:
                            sr = w.getframerate()
                            audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
                    if getattr(audio, "ndim", 1) > 1:
                        audio = audio.mean(axis=1)
                    if sr != SR:
                        n = int(len(audio) * SR / sr)
                        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
                    peak = float(np.max(np.abs(audio))) if len(audio) else 0
                    if peak > 1e-6:
                        audio = (audio * (0.85 / peak)).astype(np.float32)
            except Exception:
                audio = None

    # 2) Fallback hts_engine + labels
    if audio is None:
        ok, msg = bank.check_compatible()
        if not ok and not bank.hts_engine:
            raise RuntimeError(f"Nao foi possivel sintetizar:\n{msg}")
        pitches = [float(getattr(n, "pitch", 60)) for n in notes]
        mean_pitch = sum(pitches) / max(len(pitches), 1)
        half_tones = (mean_pitch - 60.0) + 12.0
        lab = _notes_to_lab(notes, float(tempo))
        audio = synthesize_lab(bank, lab, half_tones=half_tones)

    if progress:
        progress(1, 1)
    return audio, set()
