"""Conversor .tsvoice <-> .htsvoice (porta Python do formato usado pelo TSVoiceTool).

Formato .tsvoice:
  int32 LE  headerSize
  header    (headerSize bytes)   -> descramble + decrypt -> texto HTS (termina em "[DATA]\n")
  streams   (tamanhos vindos de [POSITION] no header, ordem das linhas/valores)
            cada stream -> descramble + decrypt
O .htsvoice resultante = header em claro + streams em claro (formato HTS aberto).
"""
from __future__ import annotations
import struct
import numpy as np

# ---------- operações bit a bit (vectorizadas) ----------
def _rol(a: np.ndarray, n: int) -> np.ndarray:
    a = a.astype(np.uint16)
    return (((a << n) | (a >> (8 - n))) & 0xFF).astype(np.uint8)

def _ror(a: np.ndarray, n: int) -> np.ndarray:
    a = a.astype(np.uint16)
    return (((a >> n) | (a << (8 - n))) & 0xFF).astype(np.uint8)

def decrypt_bytes(buf: bytes) -> bytes:
    a = np.frombuffer(buf, dtype=np.uint8).copy()
    out = np.empty_like(a)
    i = np.arange(len(a)) % 3
    m0, m1, m2 = i == 0, i == 1, i == 2
    out[m0] = ~_ror(a[m0], 4)
    out[m1] = ~_ror(_ror(a[m1], 1), 4)
    out[m2] = ~_ror(_rol(a[m2], 1), 4)
    return out.tobytes()

def encrypt_bytes(buf: bytes) -> bytes:
    a = np.frombuffer(buf, dtype=np.uint8).copy()
    out = np.empty_like(a)
    i = np.arange(len(a)) % 3
    m0, m1, m2 = i == 0, i == 1, i == 2
    out[m0] = _rol(~a[m0], 4)
    out[m1] = _rol(_rol(~a[m1], 4), 1)
    out[m2] = _ror(_rol(~a[m2], 4), 1)
    return out.tobytes()

def _perm(n: int) -> np.ndarray:
    """scrambled_index para cada index (mapa de descramble: data[i] = scr[perm[i]])."""
    idx = np.arange(n)
    return np.where(idx % 2 == 0, idx // 2, (n - 1) - idx // 2)

def descramble_bytes(buf: bytes) -> bytes:
    a = np.frombuffer(buf, dtype=np.uint8)
    return a[_perm(len(a))].tobytes()

def scramble_bytes(buf: bytes) -> bytes:
    a = np.frombuffer(buf, dtype=np.uint8)
    out = np.empty_like(a)
    out[_perm(len(a))] = a
    return out.tobytes()

# ---------- header ----------
def parse_positions(header_text: str) -> list[int]:
    part = header_text.split("[POSITION]\n")[1].split("\n[DATA]")[0]
    sizes = []
    for line in part.split("\n"):
        for rng in line.split(":")[1].split(","):
            a, b = rng.split("-")
            sizes.append(int(b) - int(a) + 1)
    return sizes

def tsvoice_to_htsvoice(data: bytes) -> bytes:
    (hsize,) = struct.unpack_from("<i", data, 0)
    pos = 4
    header = decrypt_bytes(descramble_bytes(data[pos:pos + hsize]))
    pos += hsize
    out = [header]
    for size in parse_positions(header.decode("utf-8")):
        out.append(decrypt_bytes(descramble_bytes(data[pos:pos + size])))
        pos += size
    if pos != len(data):
        print(f"[aviso] {len(data) - pos} bytes sobrando no fim do .tsvoice")
    return b"".join(out)

def htsvoice_to_tsvoice(data: bytes) -> bytes:
    marker = b"[DATA]\n"
    hsize = data.index(marker) + len(marker)
    header = data[:hsize]
    out = [struct.pack("<i", hsize), scramble_bytes(encrypt_bytes(header))]
    pos = hsize
    for size in parse_positions(header.decode("utf-8")):
        out.append(scramble_bytes(encrypt_bytes(data[pos:pos + size])))
        pos += size
    return b"".join(out)
