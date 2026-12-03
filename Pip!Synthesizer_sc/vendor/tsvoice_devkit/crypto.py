"""
Encryption / scrambling routines compatible with the original TSVoiceTool.

The scheme is:
  encrypt path:  data -> EncryptBytes -> ScrambleBytes
  decrypt path:  data -> DescrambleBytes -> DecryptBytes
"""

from __future__ import annotations


def _rol(num: int, n: int) -> int:
    n2 = 8 - n
    return ((num << n) | (num >> n2)) & 0xFF


def _ror(num: int, n: int) -> int:
    n2 = 8 - n
    return ((num >> n) | (num << n2)) & 0xFF


def scramble_bytes(data: bytes | bytearray) -> bytes:
    """Scatter bytes: even indices go to the front half, odd to the back half (reversed)."""
    length = len(data)
    scrambled = bytearray(length)
    for index in range(length):
        if index % 2 == 0:
            scrambled_index = index // 2
        else:
            last = length - 1
            backwards = index // 2
            scrambled_index = last - backwards
        scrambled[scrambled_index] = data[index]
    return bytes(scrambled)


def descramble_bytes(scrambled: bytes | bytearray) -> bytes:
    """Inverse of scramble_bytes."""
    length = len(scrambled)
    data = bytearray(length)
    for index in range(length):
        if index % 2 == 0:
            scrambled_index = index // 2
        else:
            last = length - 1
            backwards = index // 2
            scrambled_index = last - backwards
        data[index] = scrambled[scrambled_index]
    return bytes(data)


def encrypt_bytes(data: bytes | bytearray) -> bytes:
    """Apply the per-byte reversible transform (NOT + rotates) used by TSVoiceTool."""
    out = bytearray(len(data))
    for index, original in enumerate(data):
        result = original
        mod = index % 3
        if mod == 0:
            # NOT then ROL 4
            result = (~result) & 0xFF
            result = _rol(result, 4)
        elif mod == 1:
            # NOT then ROL 4 then ROL 1
            result = (~result) & 0xFF
            result = _rol(result, 4)
            result = _rol(result, 1)
        else:
            # NOT then ROL 4 then ROR 1
            result = (~result) & 0xFF
            result = _rol(result, 4)
            result = _ror(result, 1)
        out[index] = result
    return bytes(out)


def decrypt_bytes(encrypted: bytes | bytearray) -> bytes:
    """Inverse of encrypt_bytes."""
    out = bytearray(len(encrypted))
    for index, original in enumerate(encrypted):
        result = original
        mod = index % 3
        if mod == 0:
            # ROR 4 then NOT
            result = _ror(result, 4)
            result = (~result) & 0xFF
        elif mod == 1:
            # ROR 1 then ROR 4 then NOT
            result = _ror(result, 1)
            result = _ror(result, 4)
            result = (~result) & 0xFF
        else:
            # ROL 1 then ROR 4 then NOT
            result = _rol(result, 1)
            result = _ror(result, 4)
            result = (~result) & 0xFF
        out[index] = result
    return bytes(out)


def protect(data: bytes | bytearray) -> bytes:
    """Full protection used for streams and header: Encrypt then Scramble."""
    return scramble_bytes(encrypt_bytes(data))


def unprotect(data: bytes | bytearray) -> bytes:
    """Full unprotection: Descramble then Decrypt."""
    return decrypt_bytes(descramble_bytes(data))