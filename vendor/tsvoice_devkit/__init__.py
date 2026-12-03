"""
TSVoiceDevKit - Toolkit for creating, inspecting and finetuning HTS-based .tsvoice voice banks.

Compatible with the encryption scheme used by TSVoiceTool (scramble + bit operations).
"""

__version__ = "0.1.0"
__author__ = "TSVoiceDevKit"

from .crypto import encrypt_bytes, decrypt_bytes, scramble_bytes, descramble_bytes
from .voice import TSVoice, HTSVoiceHeader
from .convert import tsvoice_to_htsvoice, htsvoice_to_tsvoice

__all__ = [
    "TSVoice",
    "HTSVoiceHeader",
    "tsvoice_to_htsvoice",
    "htsvoice_to_tsvoice",
    "encrypt_bytes",
    "decrypt_bytes",
    "scramble_bytes",
    "descramble_bytes",
]