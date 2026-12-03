"""Cache em disco das notas já sintetizadas pelo resampler externo (~/.pip_synth/cache).

Cada nota renderizada é guardada com um nome derivado de um hash de tudo o que influencia o som
(resampler, ficheiro de origem, pitch, duração, parâmetros do oto, flags, tempo). Ao carregar em play
só as notas novas ou alteradas voltam a passar pelo resampler.exe; as restantes vêm do disco.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import time

from core.settings import DATA_DIR

CACHE_DIR = os.path.join(DATA_DIR, "cache")
CACHE_VERSION = "1"
MAX_BYTES = 1024 * 1024 * 1024  # 1 GB: acima disto apaga-se o que foi usado há mais tempo


def ensure_dir() -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    return CACHE_DIR


def make_key(*parts) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(CACHE_VERSION.encode())
    for p in parts:
        h.update(b"\x1f" + str(p).encode("utf-8", "replace"))
    return h.hexdigest()


def path_for(key: str) -> str:
    return os.path.join(CACHE_DIR, key + ".wav")


def file_signature(path: str) -> str:
    """Identifica um ficheiro por caminho + data + tamanho (muda se o ficheiro for alterado)."""
    try:
        st = os.stat(path)
        return f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        return os.path.abspath(path)


def entries() -> list[tuple[str, int, float]]:
    out = []
    try:
        for f in os.scandir(CACHE_DIR):
            if f.is_file():
                st = f.stat()
                out.append((f.path, st.st_size, st.st_atime if st.st_atime > st.st_mtime else st.st_mtime))
    except OSError:
        pass
    return out


def size_bytes() -> int:
    return sum(s for _, s, _ in entries())


def count() -> int:
    return len(entries())


def clear() -> int:
    """Apaga toda a cache. Devolve o número de ficheiros removidos."""
    n = len(entries())
    shutil.rmtree(CACHE_DIR, ignore_errors=True)
    return n


def touch(path: str):
    """Marca um ficheiro como usado agora (para a limpeza automática manter os mais recentes)."""
    try:
        os.utime(path, None)
    except OSError:
        pass


def trim(max_bytes: int = MAX_BYTES):
    """Se a cache passar o limite, apaga os ficheiros usados há mais tempo."""
    items = entries()
    total = sum(s for _, s, _ in items)
    if total <= max_bytes:
        return
    now = time.time()
    for path, size, used in sorted(items, key=lambda x: x[2]):
        if total <= max_bytes * 0.8:
            break
        if now - used < 5:   # não apagar o que acabou de ser escrito
            continue
        try:
            os.remove(path)
            total -= size
        except OSError:
            pass


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n} B"
