"""Leitura de voicebanks (pasta com wavs + config.ini/oto.ini, estilo UTAU).

Uma fonte (Source) abstrai de onde vêm os ficheiros: pasta no disco ou
dicionário em memória (usado pelos .chrvoice depois de desencriptados).
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass

import numpy as np

from core.i18n import tr

try:
    import soundfile as sf
except ImportError:  # fallback para testes sem soundfile
    sf = None

CONFIG_NAMES = ("config.ini", "oto.ini")
IMAGE_NAMES = ("portrait.png", "portrait.jpg", "image.png", "icon.png", "image.jpg", "icon.jpg")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
_IMAGE_AVOID = ("bg", "back", "logo", "title", "splash", "banner", "frame")
_IMAGE_HINTS = ("portrait", "image", "icon", "face", "chara", "avatar", "illust", "cover")


def _char_image_from_meta(meta: dict) -> str | None:
    """Lê a imagem indicada no character.txt: portrait= (preferido) ou image= (UTAU)."""
    return meta.get("portrait") or meta.get("image")


def pick_image(names, char_image: str | None = None) -> str | None:
    """Escolhe a imagem do personagem entre os ficheiros da raiz do voicebank.

    Ordem: `portrait=` / `image=` do character.txt → nomes habituais (portrait.png, image.png…) →
    qualquer imagem com nome sugestivo → qualquer imagem."""
    low = {n.lower(): n for n in names}
    if char_image and char_image.strip().lower() in low:
        return low[char_image.strip().lower()]
    for n in IMAGE_NAMES:
        if n in low:
            return low[n]
    imgs = sorted(n for n in names if n.lower().endswith(IMAGE_EXTS))
    good = [n for n in imgs if not any(h in n.lower() for h in _IMAGE_AVOID)]
    imgs = good or imgs  # evita fundos, logótipos e banners quando há outra imagem
    for n in imgs:
        if any(h in n.lower() for h in _IMAGE_HINTS):
            return n
    return imgs[0] if imgs else None


def _yaml_image_field(raw_bytes: bytes) -> str | None:
    try:
        import yaml
        data = yaml.safe_load(decode_text(raw_bytes))
        if isinstance(data, dict):
            val = data.get("image") or data.get("portrait")
            if isinstance(val, str) and val.strip():
                return val.strip().replace("\\", "/")
    except Exception:  # noqa: BLE001
        pass
    return None


def find_dir_image(path: str) -> bytes | None:
    """Imagem do personagem numa pasta de voicebank (character.txt image= e/ou character.yaml image:)."""
    try:
        names = [n for n in os.listdir(path) if os.path.isfile(os.path.join(path, n))]
        char_image = None
        yaml_image = None
        for n in names:
            low = n.lower()
            if low == "character.txt":
                with open(os.path.join(path, n), "rb") as f:
                    meta, _ = parse_config(decode_text(f.read()))
                char_image = _char_image_from_meta(meta)
            elif low == "character.yaml":
                with open(os.path.join(path, n), "rb") as f:
                    yaml_image = _yaml_image_field(f.read())
        for rel in (char_image, yaml_image):
            if rel:
                cand = os.path.join(path, rel.replace("/", os.sep))
                if os.path.isfile(cand):
                    with open(cand, "rb") as f:
                        return f.read()
        pick = pick_image(names, char_image or (os.path.basename(yaml_image) if yaml_image else None))
        if pick:
            with open(os.path.join(path, pick), "rb") as f:
                return f.read()
    except OSError:
        pass
    return None


def image_from_files(files: dict) -> bytes | None:
    """Imagem do personagem num voicebank já em memória ({nome: bytes}); só olha para a raiz."""
    roots = [n for n in files if "/" not in n]
    char_image = None
    for n in roots:
        if n.lower() == "character.txt":
            meta, _ = parse_config(decode_text(files[n]))
            char_image = _char_image_from_meta(meta)
    pick = pick_image(roots, char_image)
    return files[pick] if pick else None


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "shift_jis", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


# --------------------------------------------------------------------- fontes
class Source:
    def __init__(self):
        self._lower: dict[str, str] = {}

    def _index(self, names):
        self._lower = {n.lower(): n for n in names}

    def names(self) -> list[str]:
        return list(self._lower.values())

    def find(self, name: str) -> str | None:
        return self._lower.get(name.replace("\\", "/").lower())

    def read(self, name: str) -> bytes:  # pragma: no cover
        raise NotImplementedError


class DirSource(Source):
    def __init__(self, root: str):
        super().__init__()
        self.root = root
        names = []
        for dp, _, fns in os.walk(root):
            for fn in fns:
                rel = os.path.relpath(os.path.join(dp, fn), root)
                names.append(rel.replace(os.sep, "/"))
        self._index(names)

    def read(self, name: str) -> bytes:
        with open(os.path.join(self.root, *name.split("/")), "rb") as f:
            return f.read()


class MemSource(Source):
    def __init__(self, files: dict[str, bytes]):
        super().__init__()
        self.files = files
        self._index(files.keys())

    def read(self, name: str) -> bytes:
        return self.files[name]


# ------------------------------------------------------------------- entradas
@dataclass
class OtoEntry:
    wav: str          # caminho relativo dentro da fonte
    alias: str
    offset: float     # ms
    consonant: float  # ms (zona fixa, não esticada)
    cutoff: float     # ms (UTAU: >0 = distância ao fim do ficheiro; <0 = comprimento a partir do offset)
    preutter: float   # ms
    overlap: float    # ms


def _f(s: str) -> float:
    try:
        return float(s.strip())
    except ValueError:
        return 0.0


def parse_config(text: str, base: str = ""):
    """Devolve (meta, entradas). Aceita linhas oto `ficheiro.wav=alias,off,cons,cut,pre,ov`
    e secções de metadados ([Voicebank] name=, author=, description=)."""
    meta: dict[str, str] = {}
    entries: list[OtoEntry] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in ";#" or (line[0] == "[" and line[-1] == "]"):
            continue
        key, sep, val = line.partition("=")
        if not sep:
            continue
        key = key.strip()
        if key.lower().endswith(".wav"):
            p = val.split(",")
            p += ["0"] * (6 - len(p))
            alias = p[0].strip() or os.path.splitext(os.path.basename(key))[0]
            wav = (base + "/" + key if base else key).replace("\\", "/")
            entries.append(OtoEntry(wav, alias, _f(p[1]), _f(p[2]), _f(p[3]),
                                    _f(p[4]), _f(p[5])))
        else:
            meta[key.lower()] = val.strip()
    return meta, entries


# ------------------------------------------------------------------ voicebank
class VoiceBank:
    def __init__(self, source: Source, fallback_name: str | None = None):
        self.source = source
        self.meta: dict[str, str] = {}
        self.entries: dict[str, OtoEntry] = {}
        self._lower: dict[str, OtoEntry] = {}
        self.image: bytes | None = None
        self._load(fallback_name or tr("Sem nome"))

    def _load(self, fallback_name: str):
        for n in sorted(self.source.names()):
            base, _, fn = n.rpartition("/")
            if fn.lower() in CONFIG_NAMES:
                meta, entries = parse_config(decode_text(self.source.read(n)), base)
                if not base:
                    self.meta.update(meta)
                for e in entries:
                    real = self.source.find(e.wav)
                    if real is None:
                        continue
                    e.wav = real
                    self.entries.setdefault(e.alias, e)
            elif fn.lower() == "character.txt" and not base:
                m, _ = parse_config(decode_text(self.source.read(n)))
                if "name" in m and "name" not in self.meta:
                    self.meta["name"] = m["name"]
                if "image" in m:
                    self.meta.setdefault("image", m["image"])
        self._lower = {a.lower(): e for a, e in self.entries.items()}
        self.meta.setdefault("name", fallback_name)
        roots = [n for n in self.source.names() if "/" not in n]
        pick = pick_image(roots, self.meta.get("image"))
        if pick:
            self.image = self.source.read(pick)

    @property
    def name(self) -> str:
        return self.meta.get("name") or tr("Sem nome")

    def lookup(self, lyric: str) -> OtoEntry | None:
        lyric = lyric.strip()
        if lyric in self.entries:
            return self.entries[lyric]
        return self._lower.get(lyric.lower())

    def read_wav(self, entry: OtoEntry):
        """Devolve (sinal mono float64, samplerate)."""
        data = self.source.read(entry.wav)
        if sf is not None:
            x, sr = sf.read(io.BytesIO(data), dtype="float64", always_2d=True)
        else:
            from scipy.io import wavfile
            sr, x = wavfile.read(io.BytesIO(data))
            x = x.astype("float64")
            if np.abs(x).max() > 1.5:
                x = x / 32768.0
            x = x.reshape(len(x), -1)
        return x.mean(axis=1), int(sr)
