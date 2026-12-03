"""
High-level conversion helpers.
"""

from __future__ import annotations

from pathlib import Path

from .voice import TSVoice


def tsvoice_to_htsvoice(src: str | Path, dst: str | Path | None = None) -> Path:
    """Decrypt a .tsvoice into a standard .htsvoice."""
    src = Path(src)
    if dst is None:
        dst = src.with_suffix(".htsvoice")
    else:
        dst = Path(dst)
    voice = TSVoice.load(src)
    voice.save_htsvoice(dst)
    return dst


def htsvoice_to_tsvoice(src: str | Path, dst: str | Path | None = None) -> Path:
    """Encrypt a .htsvoice into a .tsvoice (compatible with the original tool)."""
    src = Path(src)
    if dst is None:
        dst = src.with_name(src.stem + ".new.tsvoice")
    else:
        dst = Path(dst)
    voice = TSVoice.load(src)
    voice.save_tsvoice(dst)
    return dst