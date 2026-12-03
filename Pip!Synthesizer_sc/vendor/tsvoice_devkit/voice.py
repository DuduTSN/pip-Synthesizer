"""
High-level representation of an HTS / TSVoice model.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .crypto import protect, unprotect


@dataclass
class HTSVoiceHeader:
    """Parsed [GLOBAL] + [STREAM] + [POSITION] sections."""

    raw_text: str
    global_params: Dict[str, str] = field(default_factory=dict)
    stream_params: Dict[str, str] = field(default_factory=dict)
    positions: Dict[str, List[Tuple[int, int]]] = field(default_factory=dict)
    # original byte ranges for each named section (after [DATA])
    section_sizes: Dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_bytes(cls, header_bytes: bytes) -> "HTSVoiceHeader":
        text = header_bytes.decode("utf-8", errors="replace")
        return cls.from_text(text)

    @classmethod
    def from_text(cls, text: str) -> "HTSVoiceHeader":
        obj = cls(raw_text=text)
        obj._parse()
        return obj

    def _parse(self) -> None:
        # Split major sections
        sections = re.split(r"\n(?=\[)", self.raw_text.strip())
        current = None
        for sec in sections:
            sec = sec.strip()
            if not sec:
                continue
            if sec.startswith("[GLOBAL]"):
                current = "global"
                body = sec[len("[GLOBAL]") :].strip()
                self._parse_kv(body, self.global_params)
            elif sec.startswith("[STREAM]"):
                current = "stream"
                body = sec[len("[STREAM]") :].strip()
                self._parse_kv(body, self.stream_params)
            elif sec.startswith("[POSITION]"):
                current = "position"
                body = sec[len("[POSITION]") :].strip()
                self._parse_positions(body)
            elif sec.startswith("[DATA]"):
                break

        # Build section_sizes from positions
        for name, ranges in self.positions.items():
            total = 0
            for start, end in ranges:
                total += end - start + 1
            self.section_sizes[name] = total

    def _parse_kv(self, body: str, target: Dict[str, str]) -> None:
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("["):
                continue
            if ":" in line:
                k, v = line.split(":", 1)
                target[k.strip()] = v.strip()

    def _parse_positions(self, body: str) -> None:
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("["):
                continue
            if ":" not in line:
                continue
            name, ranges_str = line.split(":", 1)
            name = name.strip()
            ranges: List[Tuple[int, int]] = []
            for part in ranges_str.split(","):
                part = part.strip()
                if "-" in part:
                    a, b = part.split("-", 1)
                    ranges.append((int(a), int(b)))
            self.positions[name] = ranges

    def to_text(self) -> str:
        """Rebuild a canonical header text (keeps most original formatting)."""
        # For safety we keep the original raw_text for round-trips.
        # Advanced editing can replace specific keys.
        return self.raw_text

    def summary(self) -> str:
        lines = []
        g = self.global_params
        lines.append("=== HTS Voice Header ===")
        lines.append(f"  Version          : {g.get('HTS_VOICE_VERSION', '?')}")
        lines.append(f"  Sampling rate    : {g.get('SAMPLING_FREQUENCY', '?')} Hz")
        lines.append(f"  Frame period     : {g.get('FRAME_PERIOD', '?')} samples")
        lines.append(f"  Num states       : {g.get('NUM_STATES', '?')}")
        lines.append(f"  Streams          : {g.get('STREAM_TYPE', '?')}")
        lines.append(f"  Fullcontext      : {g.get('FULLCONTEXT_FORMAT', '?')} v{g.get('FULLCONTEXT_VERSION', '?')}")
        lines.append(f"  Comment          : {g.get('COMMENT', '')}")
        lines.append("")
        lines.append("Streams:")
        for s in g.get("STREAM_TYPE", "").split(","):
            s = s.strip()
            if not s:
                continue
            vl = self.stream_params.get(f"VECTOR_LENGTH[{s}]", "?")
            msd = self.stream_params.get(f"IS_MSD[{s}]", "?")
            lines.append(f"  {s:6s}  vec={vl}  MSD={msd}")
        lines.append("")
        lines.append("Binary sections (sizes):")
        for name, size in self.section_sizes.items():
            lines.append(f"  {name:30s} {size:>10,} bytes")
        return "\n".join(lines)


class TSVoice:
    """
    In-memory representation of a .tsvoice / .htsvoice model.

    After loading you can:
      - inspect header
      - extract individual streams
      - change comment / voice-modification strings
      - re-pack to .tsvoice or .htsvoice
    """

    def __init__(self) -> None:
        self.header: Optional[HTSVoiceHeader] = None
        self.header_bytes: bytes = b""
        self.streams: Dict[str, bytes] = {}  # name -> raw binary
        self.is_encrypted_source: bool = False
        self.source_path: Optional[Path] = None

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, path: str | Path) -> "TSVoice":
        path = Path(path)
        if path.suffix.lower() == ".tsvoice":
            return cls._load_tsvoice(path)
        if path.suffix.lower() in (".htsvoice", ".hts"):
            return cls._load_htsvoice(path)
        raise ValueError(f"Unsupported extension: {path.suffix}")

    @classmethod
    def _load_tsvoice(cls, path: Path) -> "TSVoice":
        voice = cls()
        voice.is_encrypted_source = True
        voice.source_path = path

        with path.open("rb") as f:
            header_size = struct.unpack("<I", f.read(4))[0]
            protected_header = f.read(header_size)
            header_bytes = unprotect(protected_header)
            voice.header_bytes = header_bytes
            voice.header = HTSVoiceHeader.from_bytes(header_bytes)

            # Each range in POSITION is a separate encrypted chunk (TSVoiceTool)
            text = header_bytes.decode("utf-8", errors="replace")
            try:
                pos_body = text.split("[POSITION]\n")[1].split("\n[DATA]")[0]
            except IndexError:
                pos_body = text.split("[POSITION]")[1].split("[DATA]")[0]
            sizes: list[int] = []
            names: list[str] = []
            for line in pos_body.splitlines():
                line = line.strip()
                if not line or ":" not in line:
                    continue
                name, ranges_str = line.split(":", 1)
                name = name.strip()
                for part in ranges_str.split(","):
                    part = part.strip()
                    if "-" not in part:
                        continue
                    a, b = part.split("-", 1)
                    sizes.append(int(b) - int(a) + 1)
                    names.append(name)

            merged: dict[str, list[bytes]] = {}
            for name, size in zip(names, sizes):
                enc = f.read(size)
                if len(enc) != size:
                    raise IOError(f"Truncated stream {name}: expected {size}, got {len(enc)}")
                merged.setdefault(name, []).append(unprotect(enc))
            voice.streams = {n: b"".join(parts) for n, parts in merged.items()}
            voice.header.section_sizes = {n: len(d) for n, d in voice.streams.items()}

        return voice

    @classmethod
    def _load_htsvoice(cls, path: Path) -> "TSVoice":
        voice = cls()
        voice.is_encrypted_source = False
        voice.source_path = path

        data = path.read_bytes()
        # Find the end of the text header (line containing only [DATA])
        text = data.decode("utf-8", errors="replace")
        idx = text.find("\n[DATA]\n")
        if idx < 0:
            idx = text.find("\n[DATA]\r\n")
        if idx < 0:
            # fallback: look for the literal
            idx = text.find("[DATA]")
            if idx < 0:
                raise ValueError("No [DATA] marker found in htsvoice")
            # consume until end of that line
            end = text.find("\n", idx)
            if end < 0:
                end = len(text)
            header_end = end + 1
        else:
            header_end = idx + len("\n[DATA]\n")

        header_bytes = data[:header_end]
        # Normalize so that the last line is exactly "[DATA]\n"
        if not header_bytes.endswith(b"[DATA]\n"):
            # force a clean ending
            header_text = header_bytes.decode("utf-8", errors="replace")
            if "[DATA]" in header_text:
                header_text = header_text[: header_text.rfind("[DATA]")] + "[DATA]\n"
            header_bytes = header_text.encode("utf-8")

        voice.header_bytes = header_bytes
        voice.header = HTSVoiceHeader.from_bytes(header_bytes)

        # The binary part starts right after the header text
        binary = data[len(header_bytes) :]
        offset = 0
        for name, size in voice.header.section_sizes.items():
            voice.streams[name] = binary[offset : offset + size]
            offset += size

        if offset != len(binary):
            # Some files may have trailing padding; we keep what we have
            pass

        return voice

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def save_htsvoice(self, path: str | Path) -> None:
        path = Path(path)
        header = self.header_bytes
        if not header.endswith(b"\n"):
            header += b"\n"
        # Ensure [DATA] is present
        if b"[DATA]" not in header:
            header += b"[DATA]\n"

        parts = [header]
        for name in self.header.section_sizes:
            parts.append(self.streams[name])
        path.write_bytes(b"".join(parts))

    def save_tsvoice(self, path: str | Path) -> None:
        """Grava um .tsvoice compatível com o CeVIO.

        IMPORTANTE: o original cifra o cabeçalho e *cada intervalo* de [POSITION] à parte (a cifra
        reinicia o ciclo de 3 bytes e a baralhação em cada bloco). Secções com vários intervalos, como
        STREAM_WIN[*] (3 blocos), têm de ser cifradas bloco a bloco; cifrar a secção inteira de uma vez
        (versão antiga) produz um ficheiro que o CeVIO não lê corretamente.
        """
        path = Path(path)
        header = self.header_bytes
        parts = [struct.pack("<I", len(header)), protect(header)]
        consumed: dict[str, int] = {}
        for name, ranges in self.header.positions.items():
            for a, b in ranges:
                size = b - a + 1
                off = consumed.get(name, 0)
                chunk = self.streams[name][off:off + size]
                if len(chunk) != size:
                    raise ValueError(f"{name}: dados insuficientes ({len(chunk)} != {size})")
                parts.append(protect(chunk))
                consumed[name] = off + size
        path.write_bytes(b"".join(parts))

    # ------------------------------------------------------------------
    # Editing helpers
    # ------------------------------------------------------------------

    def set_comment(self, comment: str) -> None:
        """Replace the COMMENT field in the header."""
        text = self.header_bytes.decode("utf-8", errors="replace")
        new_text, n = re.subn(
            r"(COMMENT:)[^\n]*",
            rf"\g<1>{comment}",
            text,
            count=1,
        )
        if n == 0:
            # insert after FULLCONTEXT_VERSION or at end of GLOBAL
            new_text = text.replace(
                "[GLOBAL]",
                f"[GLOBAL]\nCOMMENT:{comment}",
                1,
            )
        self.header_bytes = new_text.encode("utf-8")
        self.header = HTSVoiceHeader.from_bytes(self.header_bytes)

    def clone(self) -> "TSVoice":
        """Deep copy of the voice (useful as starting point for a new bank)."""
        v = TSVoice()
        v.header_bytes = bytes(self.header_bytes)
        v.header = HTSVoiceHeader.from_bytes(v.header_bytes)
        v.streams = {k: bytes(val) for k, val in self.streams.items()}
        v.is_encrypted_source = self.is_encrypted_source
        return v

    def info(self) -> str:
        if self.header is None:
            return "Empty voice"
        src = f"Source: {self.source_path} ({'encrypted' if self.is_encrypted_source else 'plain'})"
        return src + "\n\n" + self.header.summary()