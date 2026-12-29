"""Biblioteca de cantores: lista persistente de pastas UTAU e ficheiros .chrvoice."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys

from . import crypto
from .diffsinger import DiffSingerBank, is_diffsinger, read_meta as ds_meta
from .leapsinger import LeapSingerBank, is_leapsinger, read_meta as ls_meta
from .nnsvs_bank import NNSVSBank, is_nnsvs, read_meta as nn_meta
from .hts_bank import HTSBank, is_hts_bank, read_meta as hts_meta
from .dsvariance import detect as ds_variance
from .voicebank import (DirSource, MemSource, VoiceBank, decode_text, find_dir_image, image_from_files,
                        parse_config)

DATA_DIR = os.path.join(os.path.expanduser("~"), ".pip_synth")
LIB_FILE = os.path.join(DATA_DIR, "library.json")
OLD_LIB_FILE = os.path.join(os.path.expanduser("~"), ".chrvoice_studio", "library.json")
PORTRAITS_FILE = os.path.join(DATA_DIR, "portraits.json")  # {cantor: imagem escolhida pelo utilizador}
PORTRAIT_CACHE = os.path.join(DATA_DIR, "portraits")      # imagens de personagem extraídas de .chrvoice


def bundled_voice_paths() -> list[str]:
    """Voicebanks .chrvoice incluídos ao lado do programa (ou na pasta do projeto)."""
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else \
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    root = os.path.join(base, "voices")
    if not os.path.isdir(root):
        return []
    return [os.path.join(root, name) for name in sorted(os.listdir(root), key=str.casefold)
            if name.lower().endswith(".chrvoice") and os.path.isfile(os.path.join(root, name))]


def is_chrvoice(path: str) -> bool:
    return path.lower().endswith(".chrvoice") and os.path.isfile(path)


def is_hts(path: str) -> bool:
    return is_hts_bank(path)


class Library:
    def __init__(self):
        self.paths: list[str] = []
        self.passwords: dict[str, str] = {}  # só em memória, nunca gravadas
        self.portraits: dict[str, str] = {}
        self.load()

    def load(self):
        try:
            with open(LIB_FILE if os.path.exists(LIB_FILE) else OLD_LIB_FILE, "r",
                      encoding="utf-8") as f:
                self.paths = [p for p in json.load(f) if os.path.exists(p)]
        except (OSError, ValueError):
            self.paths = []
        known = {os.path.normcase(os.path.abspath(path)) for path in self.paths}
        for path in bundled_voice_paths():
            key = os.path.normcase(os.path.abspath(path))
            if key not in known:
                self.paths.append(path)
                known.add(key)
        try:
            with open(PORTRAITS_FILE, "r", encoding="utf-8") as f:
                self.portraits = {k: v for k, v in json.load(f).items() if isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            self.portraits = {}

    def save(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(LIB_FILE, "w", encoding="utf-8") as f:
            json.dump(self.paths, f, ensure_ascii=False, indent=1)

    def add(self, path: str):
        path = os.path.abspath(path)
        if path not in self.paths:
            self.paths.append(path)
            self.save()

    def remove(self, path: str):
        if path in self.paths:
            self.paths.remove(path)
            self.save()

    def info(self, path: str) -> dict:
        """Informação rápida sem desencriptar (para a lista)."""
        if is_chrvoice(path):
            h = crypto.read_header(path)
            return {"name": h.get("name", os.path.basename(path)),
                    "author": h.get("author", ""), "description": h.get("description", ""),
                    "engine": h.get("engine", ""),
                    "encrypted": True, "protected": h["protected"], "path": path}
        if is_hts_bank(path):
            m = hts_meta(path)
            return {"name": m["name"], "author": m["author"], "description": m["description"],
                    "encrypted": path.lower().endswith(".tsvoice"), "protected": False,
                    "hts": True, "path": path}
        if is_nnsvs(path):
            m = nn_meta(path)
            return {"name": m["name"], "author": m["author"], "description": m["description"],
                    "encrypted": False, "protected": False, "nnsvs": True, "path": path}
        if is_leapsinger(path):
            m = ls_meta(path)
            return {"name": m["name"], "author": m["author"], "description": m["description"],
                    "encrypted": False, "protected": False, "leapsinger": True, "path": path}
        if is_diffsinger(path):
            m = ds_meta(path)
            return {"name": m["name"], "author": m["author"], "description": m["description"],
                    "encrypted": False, "protected": False, "diffsinger": True, "variance": ds_variance(path),
                    "path": path}
        meta = {}
        cfg = os.path.join(path, "config.ini")
        if not os.path.exists(cfg):
            cfg = os.path.join(path, "oto.ini")
        if os.path.exists(cfg):
            with open(cfg, "rb") as f:
                meta, _ = parse_config(decode_text(f.read()))
        return {"name": meta.get("name", os.path.basename(path.rstrip("/\\"))),
                "author": meta.get("author", ""), "description": meta.get("description", ""),
                "engine": meta.get("engine", ""),
                "encrypted": False, "protected": False, "path": path}

    def set_portrait(self, path: str, image_path: str | None):
        """Define (ou, com None, remove) a imagem escolhida pelo utilizador para um cantor."""
        if image_path:
            self.portraits[path] = os.path.abspath(image_path)
        else:
            self.portraits.pop(path, None)
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(PORTRAITS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.portraits, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def image(self, path: str) -> bytes | None:
        """Imagem do personagem: a escolhida pelo utilizador, ou a da pasta do voicebank
        (character.txt «image=», image.png, icon.png… ou qualquer imagem na raiz).
        Num .chrvoice: a imagem guardada no cabeçalho (ficheiros novos) ou a que já foi extraída
        para a cache de imagens (só a imagem do personagem; as amostras nunca saem do ficheiro)."""
        custom = self.portraits.get(path)
        if custom and os.path.isfile(custom):
            try:
                with open(custom, "rb") as f:
                    return f.read()
            except OSError:
                pass
        if os.path.isdir(path):
            return find_dir_image(path)
        if is_chrvoice(path):
            try:
                b64 = crypto.read_header(path).get("image")
                if b64:
                    return base64.b64decode(b64)
            except Exception:  # noqa: BLE001
                pass
            return self._cached_image(path)
        return None

    # --- imagem dos .chrvoice (cache em disco só da imagem do personagem)
    def _cache_file(self, path: str) -> str:
        st = os.stat(path)
        key = hashlib.blake2b(f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8"),
                              digest_size=12).hexdigest()
        return os.path.join(PORTRAIT_CACHE, key + ".img")

    def _cached_image(self, path: str) -> bytes | None:
        try:
            with open(self._cache_file(path), "rb") as f:
                return f.read()
        except OSError:
            return None

    def _store_image(self, path: str, data: bytes | None):
        if not data:
            return
        try:
            os.makedirs(PORTRAIT_CACHE, exist_ok=True)
            with open(self._cache_file(path), "wb") as f:
                f.write(data)
        except OSError:
            pass

    def extract_image(self, path: str, progress=None) -> bytes | None:
        """Desencripta o .chrvoice em memória só para tirar a imagem do personagem (e guarda-a em cache).
        Com palavra-passe só funciona se o cantor já tiver sido aberto nesta sessão."""
        data = self.image(path)
        if data:
            return data
        files = crypto.open_chrvoice(path, self.passwords.get(path))
        data = image_from_files(files)
        self._store_image(path, data)
        return data

    def open_bank(self, path: str, password: str | None = None):
        if is_chrvoice(path):
            pw = password or self.passwords.get(path)
            files = crypto.open_chrvoice(path, pw)
            if pw:
                self.passwords[path] = pw
            self._store_image(path, image_from_files(files))   # a imagem passa a aparecer na lista de cantores
            name = crypto.read_header(path).get("name", "")
            return VoiceBank(MemSource(files), name)
        if is_hts_bank(path):
            return HTSBank(path)
        if is_nnsvs(path):
            return NNSVSBank(path)
        if is_leapsinger(path):
            return LeapSingerBank(path)
        if is_diffsinger(path):
            return DiffSingerBank(path)
        return VoiceBank(DirSource(path), os.path.basename(path.rstrip("/\\")))
