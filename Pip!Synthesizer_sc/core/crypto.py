"""Formato .chrvoice: pasta de voicebank → zip → AES-256-GCM.

Layout do ficheiro:
  MAGIC(8) | versão(1) | flags(1) | tam_cabeçalho(4, BE) | cabeçalho JSON (UTF-8, em claro)
  | salt(16) | nonce(12) | ciphertext+tag

O cabeçalho (nome, autor, descrição) fica em claro para a lista de cantores
funcionar sem palavra-passe, mas é autenticado (AAD) – qualquer alteração invalida o ficheiro.
Sem palavra-passe é usada uma chave embutida: isto ofusca os ficheiros mas NÃO protege
contra quem tiver o código. Para proteção real use palavra-passe.
"""
from __future__ import annotations

import io
import json
import os
import struct
import time
import zipfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from core.i18n import tr

MAGIC = b"CHRVOICE"
VERSION = 1
FLAG_PASSWORD = 1
_DEFAULT_SECRET = b"chrvoice-studio/default-key/v1"


class WrongPasswordError(Exception):
    pass


class InvalidChrVoice(Exception):
    pass


def _derive(password: str | None, salt: bytes) -> bytes:
    secret = password.encode("utf-8") if password else _DEFAULT_SECRET
    return Scrypt(salt=salt, length=32, n=2 ** 14, r=8, p=1).derive(secret)


def _split(blob: bytes):
    if blob[:8] != MAGIC:
        raise InvalidChrVoice(tr("Não é um ficheiro .chrvoice válido."))
    version, flags, hlen = struct.unpack(">BBI", blob[8:14])
    if version > VERSION:
        raise InvalidChrVoice(tr("Versão do .chrvoice mais recente do que este programa."))
    hstart = 14
    header = json.loads(blob[hstart:hstart + hlen].decode("utf-8"))
    p = hstart + hlen
    salt, nonce, ct = blob[p:p + 16], blob[p + 16:p + 28], blob[p + 28:]
    return flags, header, blob[:p], salt, nonce, ct


def read_header(path: str) -> dict:
    """Lê só o cabeçalho (rápido, não precisa de palavra-passe)."""
    with open(path, "rb") as f:
        fixed = f.read(14)
        if fixed[:8] != MAGIC:
            raise InvalidChrVoice(tr("Não é um ficheiro .chrvoice válido."))
        _, flags, hlen = struct.unpack(">BBI", fixed[8:14])
        header = json.loads(f.read(hlen).decode("utf-8"))
    header["protected"] = bool(flags & FLAG_PASSWORD)
    return header


def write_encrypted(raw: bytes, out_path: str, password: str | None = None,
                    meta: dict | None = None) -> None:
    """Zip em memória → cabeçalho + AES-256-GCM → ficheiro no disco."""
    header = {"name": os.path.basename(os.path.normpath(out_path)), "author": "",
              "description": "", "created": int(time.time())}
    header.update(meta or {})
    hbytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
    flags = FLAG_PASSWORD if password else 0
    prefix = MAGIC + struct.pack(">BBI", VERSION, flags, len(hbytes)) + hbytes
    salt, nonce = os.urandom(16), os.urandom(12)
    ct = AESGCM(_derive(password, salt)).encrypt(nonce, raw, prefix)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(prefix + salt + nonce + ct)


def write_chrvoice(files: dict[str, bytes], out_path: str, password: str | None = None,
                   meta: dict | None = None) -> None:
    """Escreve {nome: bytes} já em forma .chrvoice (usado pelos suplementos «vocal»)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for name, data in files.items():
            z.writestr(name, data)
    write_encrypted(buf.getvalue(), out_path, password, meta)


def pack_folder(folder: str, out_path: str, password: str | None = None,
                meta: dict | None = None, progress=None) -> None:
    files = []
    for dp, _, fns in os.walk(folder):
        for fn in fns:
            full = os.path.join(dp, fn)
            files.append((full, os.path.relpath(full, folder).replace(os.sep, "/")))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for i, (full, rel) in enumerate(files):
            z.write(full, rel)
            if progress:
                progress(i + 1, len(files))
    header = {"name": os.path.basename(os.path.normpath(folder)), "author": "",
              "description": "", "created": int(time.time())}
    header.update(meta or {})
    write_encrypted(buf.getvalue(), out_path, password, header)


def open_chrvoice_bytes(blob: bytes, password: str | None = None) -> dict[str, bytes]:
    """Desencripta um .chrvoice já em memória (nada é escrito no disco)."""
    flags, _, prefix, salt, nonce, ct = _split(blob)
    if (flags & FLAG_PASSWORD) and not password:
        raise WrongPasswordError(tr("Este cantor requer palavra-passe."))
    try:
        raw = AESGCM(_derive(password if flags & FLAG_PASSWORD else None, salt)) \
            .decrypt(nonce, ct, prefix)
    except InvalidTag:
        raise WrongPasswordError(tr("Palavra-passe errada ou ficheiro corrompido."))
    out = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            if not info.is_dir():
                out[info.filename] = z.read(info)
    return out


def open_chrvoice(path: str, password: str | None = None) -> dict[str, bytes]:
    """Desencripta em memória (nada é escrito no disco). Devolve {nome: bytes}."""
    with open(path, "rb") as f:
        return open_chrvoice_bytes(f.read(), password)
