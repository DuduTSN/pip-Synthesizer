"""
Empacotar / desembrulhar .chrvoice (formato do pip_synth).

Layout:
  MAGIC(8) | versão(1) | flags(1) | tam_cabeçalho(4, BE) | cabeçalho JSON (UTF-8)
  | salt(16) | nonce(12) | ciphertext+tag  (AES-256-GCM sobre um ZIP)

Compatível com pip_synth/core/crypto.py
"""

from __future__ import annotations

import io
import json
import os
import struct
import time
import zipfile
from pathlib import Path
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"CHRVOICE"
VERSION = 1
FLAG_PASSWORD = 1
_DEFAULT_SECRET = b"chrvoice-studio/default-key/v1"


class ChrVoiceError(Exception):
    pass


class WrongPassword(ChrVoiceError):
    pass


def _derive(password: str | None, salt: bytes) -> bytes:
    secret = password.encode("utf-8") if password else _DEFAULT_SECRET
    return Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(secret)


def pack_folder(
    folder: str | Path,
    out_path: str | Path,
    password: str | None = None,
    meta: dict | None = None,
) -> Path:
    """Pasta UTAU (wavs + config.ini) → ficheiro .chrvoice."""
    folder = Path(folder)
    out_path = Path(out_path)
    buf = io.BytesIO()
    files = []
    for dp, _, fns in os.walk(folder):
        for fn in fns:
            full = Path(dp) / fn
            rel = full.relative_to(folder).as_posix()
            files.append((full, rel))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for full, rel in files:
            z.write(full, rel)

    header = {
        "name": folder.name,
        "author": "",
        "description": "",
        "created": int(time.time()),
    }
    if meta:
        header.update(meta)
    hbytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
    flags = FLAG_PASSWORD if password else 0
    prefix = MAGIC + struct.pack(">BBI", VERSION, flags, len(hbytes)) + hbytes
    salt, nonce = os.urandom(16), os.urandom(12)
    ct = AESGCM(_derive(password, salt)).encrypt(nonce, buf.getvalue(), prefix)
    out_path.write_bytes(prefix + salt + nonce + ct)
    return out_path


def unpack_chrvoice(
    path: str | Path,
    password: str | None = None,
) -> dict[str, bytes]:
    """Desencripta em memória → {caminho_relativo: bytes}."""
    path = Path(path)
    blob = path.read_bytes()
    if blob[:8] != MAGIC:
        raise ChrVoiceError("Não é um ficheiro .chrvoice válido.")
    version, flags, hlen = struct.unpack(">BBI", blob[8:14])
    if version > VERSION:
        raise ChrVoiceError("Versão do .chrvoice mais recente do que este toolkit.")
    hstart = 14
    prefix = blob[: hstart + hlen]
    p = hstart + hlen
    salt, nonce, ct = blob[p : p + 16], blob[p + 16 : p + 28], blob[p + 28 :]
    if (flags & FLAG_PASSWORD) and not password:
        raise WrongPassword("Este cantor requer palavra-passe.")
    try:
        raw = AESGCM(_derive(password if flags & FLAG_PASSWORD else None, salt)).decrypt(
            nonce, ct, prefix
        )
    except Exception as e:
        raise WrongPassword("Palavra-passe errada ou ficheiro corrompido.") from e
    out: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            if not info.is_dir():
                out[info.filename] = z.read(info)
    return out


def read_header(path: str | Path) -> dict:
    path = Path(path)
    with path.open("rb") as f:
        fixed = f.read(14)
        if fixed[:8] != MAGIC:
            raise ChrVoiceError("Não é um ficheiro .chrvoice válido.")
        _, flags, hlen = struct.unpack(">BBI", fixed[8:14])
        header = json.loads(f.read(hlen).decode("utf-8"))
    header["protected"] = bool(flags & FLAG_PASSWORD)
    return header