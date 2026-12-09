"""Suplementos (.pipsynth) da pasta «ext», lida ao arrancar.

A pasta `ext/` fica **ao lado do programa** (ao lado do `pip_synth.exe` no executável, na
raiz do projeto a correr do código-fonte) e não dentro do `_MEIPASS`, por isso os ficheiros
que o utilizador lá põe continuam a ser lidos depois de criar o .exe.

Cada `.pipsynth` é um zip compactado e encriptado com AES-256-GCM, como o .chrvoice:

    MAGIC(8) | versão(1) | flags(1) | tam_cabeçalho(4, BE) | cabeçalho JSON (em claro)
    | salt(16) | nonce(12) | ciphertext+tag

O `extconfig.txt` do pacote vem copiado para o cabeçalho (`config`), por isso a lista de
suplementos não precisa de desencriptar nada. O cabeçalho é autenticado (AAD) e traz ainda
uma assinatura HMAC-SHA256 (`license`) feita pela ferramenta de empacotamento; se o pacote
exigir código de comprador, traz `keycheck` com o HMAC de cada código aceite e o utilizador
escreve o código em *Suplementos* (guardado em `~/.pip_synth/licenses.json`).

Tipos (campo `type=` do extconfig.txt):

    vocal  → voicebank: materializa-se em ~/.pip_synth/ext_data/<id>.chrvoice e entra na
             biblioteca de cantores (desativar tira-o da lista e apaga o ficheiro);
             a pasta pode levar os wavs soltos (wavs + config.ini / oto.ini) OU um
             .chrvoice já empacotado ao lado do extconfig.txt — nos dois casos a voz
             carrega (o .chrvoice é aberto por dentro)
    theme  → tema novo (theme.json) registado em ui/theme.py, aparece em Definições/Ver
    sound  → resampler (um executável) ou vocoder (pasta para ~/.pip_synth/vocoders)
    lang   → phonemizer: base (cv, direct, vcv ou cvvc) + tabela «letra = alias» (aliases.txt)

Estado (ativos e códigos de licença) em `~/.pip_synth/ext_state.json` e `licenses.json`.
"""
from __future__ import annotations

import dataclasses
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from core.i18n import tr

MAGIC = b"PIPSYNTH"
VERSION = 1
FLAG_CODE = 1                       # só informativo: o que manda é config.require_code (assinado)
_SECRET = b"pipsynth/ext/key/v1"    # chave embutida: ofusca o conteúdo, não protege quem tem o código
TYPES = ("vocal", "theme", "sound", "lang")

DATA_DIR = ((os.environ.get("PIPSYNTH_DATA_DIR") or "").strip()
            or os.path.join(os.path.expanduser("~"), ".pip_synth"))
STATE_FILE = os.path.join(DATA_DIR, "ext_state.json")
LICENSES_FILE = os.path.join(DATA_DIR, "licenses.json")
EXTRACT_DIR = os.path.join(DATA_DIR, "ext_data")
VOCODER_DIR = os.path.join(DATA_DIR, "vocoders")

README_TEXT = """pip!Synthesizer – pasta de suplementos
======================================

Coloque aqui os ficheiros .pipsynth (suplementos) e clique em «Atualizar» na página
Suplementos do menu principal (ou reinicie o programa).

Cada suplemento é um ficheiro único .pipsynth, com o tipo, o nome e a versão escritos num
extconfig.txt dentro do próprio pacote. Para criar os seus, use a ferramenta
«ext_pack_tool.py» que vem no código-fonte.

Este ficheiro pode ser apagado.
"""


class InvalidPipsynth(Exception):
    pass


class ExtError(Exception):
    """Erro de um suplemento (mensagem já traduzida)."""


# ------------------------------------------------------------------ pastas e estado
def program_dir() -> str:
    """Pasta do programa: ao lado do .exe quando está congelado, a raiz do projeto caso contrário."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ext_dir() -> str:
    """Pasta dos suplementos. Por omissão é `ext/` ao lado do programa; a variável de
    ambiente PIPSYNTH_EXT_DIR muda-a (testes e instalações em pastas só de leitura)."""
    override = (os.environ.get("PIPSYNTH_EXT_DIR") or "").strip()
    if override:
        return override
    return os.path.join(program_dir(), "ext")


def ensure_ext_dir() -> str:
    """Cria a pasta ext/ (com um LEIA-ME) se ainda não existir; devolve a pasta."""
    d = ext_dir()
    try:
        os.makedirs(d, exist_ok=True)
        note = os.path.join(d, "LEIA-ME.txt")
        if not os.path.exists(note):
            with open(note, "w", encoding="utf-8") as f:
                f.write(README_TEXT)
    except OSError:
        pass
    return d


def open_ext_dir() -> None:
    """Abre a pasta ext/ no explorador de ficheiros."""
    d = ensure_ext_dir()
    try:
        if os.name == "nt":
            os.startfile(d)            # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", d])
        else:
            subprocess.Popen(["xdg-open", d])
    except OSError:
        pass


def _load_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save_json(path: str, data) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


_state: dict = {"active": []}
_licenses: dict = {}
_loaded: dict[str, dict] = {}       # id -> {"type", "undo"}
_library = None                      # core.library.Library (definido em init())


def load_state() -> None:
    global _state, _licenses
    st = _load_json(STATE_FILE, {})
    _state = {"active": [str(x) for x in st.get("active", [])] if isinstance(st, dict) else []}
    lc = _load_json(LICENSES_FILE, {})
    _licenses = {str(k): str(v) for k, v in lc.items()} if isinstance(lc, dict) else {}


def save_state() -> None:
    _save_json(STATE_FILE, _state)


def save_licenses() -> None:
    _save_json(LICENSES_FILE, _licenses)


def active_ids() -> list[str]:
    return list(_state.get("active", []))


def _set_active(pid: str, on: bool) -> None:
    ids = [x for x in _state.get("active", []) if x != pid]
    if on:
        ids.append(pid)
    _state["active"] = ids
    save_state()


# ------------------------------------------------------------------ extconfig.txt
def parse_extconfig(text: str) -> dict:
    """`chave = valor` por linha; linhas e comentários começados por # são ignorados."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.search(r"(?:^|\s)#", line)      # comentário depois do valor: «type=vocal # voz»
        if m:
            line = line[:m.start()].strip()
        if not line:
            continue
        sep = "=" if "=" in line else (":" if ":" in line else None)
        if not sep:
            continue
        k, _, v = line.partition(sep)
        out[k.strip().lower()] = v.strip()
    return out


def read_extconfig(folder: str) -> dict:
    path = os.path.join(folder, "extconfig.txt")
    if not os.path.isfile(path):
        raise ExtError(tr("Falta o ficheiro extconfig.txt na pasta do suplemento."))
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return parse_extconfig(f.read())


def _require(cfg: dict, key: str, hint: str) -> str:
    v = (cfg.get(key) or "").strip()
    if not v:
        raise ExtError(tr("O extconfig.txt precisa de «{key}» ({hint}).", key=key, hint=hint))
    return v


def validate_config(cfg: dict) -> dict:
    """Confere o extconfig.txt e devolve-o normalizado (ou levanta ExtError)."""
    t = (cfg.get("type") or "").lower()
    if t not in TYPES:
        raise ExtError(tr("O campo «type» tem de ser um de: {t}.", t=", ".join(TYPES)))
    cfg["type"] = t
    if t == "sound":
        kind = (cfg.get("sound") or "").lower()
        if kind not in ("resampler", "vocoder"):
            raise ExtError(tr("Um suplemento «sound» precisa de «sound=resampler» ou «sound=vocoder»."))
        cfg["sound"] = kind
        if kind == "resampler":
            _require(cfg, "file", "o executável, ex.: file=resampler.exe")
        else:
            _require(cfg, "vocoder", "o nome da pasta do vocoder, ex.: vocoder=nsf_hifigan")
    elif t == "lang":
        base = (cfg.get("base") or "cv").lower()
        if base not in ("cv", "direct", "vcv", "cvvc"):
            raise ExtError(tr("«base» tem de ser cv, direct, vcv ou cvvc (não é: {b}).", b=base))
        cfg["base"] = base
    elif t == "theme":
        cfg.setdefault("file", "theme.json")
    return cfg


# ------------------------------------------------------------------ assinatura e licença
def _canonical(header: dict) -> str:
    d = {k: v for k, v in header.items() if k not in ("license", "keycheck")}
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sign(header: dict) -> str:
    """Assinatura HMAC-SHA256 do cabeçalho (sem `license`/`keycheck`)."""
    return hmac.new(_SECRET, _canonical(header).encode("utf-8"), hashlib.sha256).hexdigest()


def signature_ok(header: dict) -> bool:
    want = header.get("license") or ""
    return bool(want) and hmac.compare_digest(want, sign(header))


def code_hash(pid: str, code: str) -> str:
    return hmac.new(_SECRET, f"code|{pid}|{code.strip()}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def check_code(pid: str, code: str, header: dict) -> bool:
    """True se `code` for um dos códigos com que o pacote foi empacotado."""
    want = code_hash(pid, code)
    return any(hmac.compare_digest(want, k) for k in (header.get("keycheck") or []))


def make_code() -> str:
    """Código de comprador aleatório (4 grupos de 4 carateres)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = os.urandom(16)
    return "-".join("".join(alphabet[b % len(alphabet)] for b in raw[i:i + 4]) for i in range(0, 16, 4))


def code_required_of(header: dict, cfg: dict | None = None) -> bool:
    """O pacote exige código? O que manda é `require_code` no config (está assinado)."""
    cfg = cfg if cfg is not None else (header.get("config") or {})
    return (cfg.get("require_code") or "").strip().lower() in ("1", "yes", "true", "sim", "y")


# ------------------------------------------------------------------ ler/escrever .pipsynth
def _split(blob: bytes):
    if blob[:8] != MAGIC:
        raise InvalidPipsynth(tr("Não é um ficheiro .pipsynth válido."))
    version, flags, hlen = struct.unpack(">BBI", blob[8:14])
    if version > VERSION:
        raise InvalidPipsynth(tr("Versão do suplemento mais recente do que este programa."))
    hstart = 14
    try:
        header = json.loads(blob[hstart:hstart + hlen].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise InvalidPipsynth(tr("Cabeçalho do suplemento ilegível: {e}", e=e))
    p = hstart + hlen
    salt, nonce, ct = blob[p:p + 16], blob[p + 16:p + 28], blob[p + 28:]
    return flags, header, blob[:p], salt, nonce, ct


def read_header(path: str) -> dict:
    """Lê só o cabeçalho (rápido, sem desencriptar). Inclui `signature_ok` e `code_required`."""
    with open(path, "rb") as f:
        flags, header, _, _, _, _ = _split(f.read())
    header["signature_ok"] = signature_ok(header)
    header["code_required"] = code_required_of(header)
    header["protected"] = bool(flags & FLAG_CODE)
    return header


def _derive(salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2 ** 14, r=8, p=1).derive(_SECRET)


def open_pipsynth(path: str) -> dict[str, bytes]:
    """Desencripta em memória (nada é escrito no disco). Devolve {nome: bytes}."""
    with open(path, "rb") as f:
        flags, header, prefix, salt, nonce, ct = _split(f.read())
    try:
        raw = AESGCM(_derive(salt)).decrypt(nonce, ct, prefix)
    except InvalidTag:
        raise InvalidPipsynth(tr("Ficheiro do suplemento corrompido ou alterado."))
    out = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            if not info.is_dir():
                out[info.filename] = z.read(info)
    return out


def unwrap_chrvoice(files: dict[str, bytes]) -> dict[str, bytes]:
    """Suplemento «vocal» com um `.chrvoice` dentro: devolve os ficheiros de dentro dele.

    A pasta do suplemento pode levar o voicebank solto (wavs + config.ini) OU um
    `.chrvoice` já empacotado ao lado do extconfig.txt — nos dois casos a voz tem de
    carregar, por isso o .chrvoice é aberto por dentro e é ele que vai no pacote.
    """
    from core import crypto
    names = sorted(n for n in files if n.lower().endswith(".chrvoice"))
    if not names:
        return files
    if len(names) > 1:
        raise ExtError(tr("O suplemento tem {n} ficheiros .chrvoice — deixe apenas um na pasta.",
                          n=len(names)))
    try:
        inner = crypto.open_chrvoice_bytes(files[names[0]])
    except crypto.WrongPasswordError as e:
        raise ExtError(str(e))            # «Este cantor requer palavra-passe.» / corrompido
    except crypto.InvalidChrVoice as e:
        raise ExtError(tr("Não é um ficheiro .chrvoice válido: {e}", e=e))
    out = {n: b for n, b in files.items() if n not in names}
    out.update(inner)
    return out


def _pack_image(folder: str) -> str:
    """Imagem do personagem/capa do pacote (base64), se houver uma na raiz."""
    try:
        from core.voicebank import find_dir_image
        data = find_dir_image(folder)
    except Exception:  # noqa: BLE001
        data = None
    if not data or len(data) > 1_500_000:
        return ""
    import base64
    return base64.b64encode(data).decode("ascii")


def build_header(folder: str, cfg: dict, codes: tuple | list = ()) -> dict:
    """Cabeçalho do .pipsynth a partir da pasta e do extconfig.txt (assinado)."""
    cfg = validate_config(cfg)
    pid = (cfg.get("id") or os.path.basename(os.path.normpath(folder))).strip()
    header = {
        "id": pid,
        "name": (cfg.get("name") or pid).strip(),
        "author": (cfg.get("author") or "").strip(),
        "description": (cfg.get("description") or "").strip(),
        "type": cfg["type"],
        "version": (cfg.get("version") or "1.0").strip(),
        "created": int(time.time()),
        "config": cfg,
        "image": _pack_image(folder),
    }
    header["license"] = sign(header)
    if code_required_of(header, cfg) and codes:
        header["keycheck"] = [code_hash(pid, c) for c in codes]
    return header


def pack_folder(folder: str, out_path: str, codes: tuple | list = (), progress=None) -> str:
    """Pasta (com extconfig.txt) → .pipsynth. Usado pela ferramenta ext_pack_tool.py."""
    folder = os.path.abspath(folder)
    header = build_header(folder, read_extconfig(folder), codes)
    flags = FLAG_CODE if code_required_of(header) else 0
    files = []
    for dp, dns, fns in os.walk(folder):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for fn in sorted(fns):
            if fn.startswith("."):
                continue
            full = os.path.join(dp, fn)
            files.append((full, os.path.relpath(full, folder).replace(os.sep, "/")))
    if not files:
        raise ExtError(tr("A pasta do suplemento está vazia."))
    entries = None
    if str(header.get("type") or "") == "vocal" and \
            any(rel.lower().endswith(".chrvoice") for _, rel in files):
        # a voz já vem empacotada: põe no .pipsynth o conteúdo de dentro do .chrvoice
        blobs = {}
        for full, rel in files:
            with open(full, "rb") as f:
                blobs[rel] = f.read()
        entries = list(unwrap_chrvoice(blobs).items())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        if entries is not None:
            for i, (name, data) in enumerate(entries):
                z.writestr(name, data)
                if progress:
                    progress(i + 1, len(entries))
        else:
            for i, (full, rel) in enumerate(files):
                z.write(full, rel)
                if progress:
                    progress(i + 1, len(files))
    hbytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
    prefix = MAGIC + struct.pack(">BBI", VERSION, flags, len(hbytes)) + hbytes
    salt, nonce = os.urandom(16), os.urandom(12)
    ct = AESGCM(_derive(salt)).encrypt(nonce, buf.getvalue(), prefix)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(prefix + salt + nonce + ct)
    return out_path


# ------------------------------------------------------------------ lista da pasta ext
def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)[:80] or "ext"


def _engine_id(info: dict) -> str:
    return "ext." + _safe(info["id"])


def _describe(path: str, filename: str) -> dict:
    info = {"path": path, "file": filename, "id": os.path.splitext(filename)[0],
            "name": os.path.splitext(filename)[0], "author": "", "description": "",
            "type": "", "version": "", "config": {}, "image": "", "size": 0,
            "signature_ok": False, "code_required": False, "licensed": False,
            "active": False, "error": ""}
    try:
        info["size"] = os.path.getsize(path)
        h = read_header(path)
    except Exception as e:  # noqa: BLE001  (ficheiro inválido: fica na lista com o erro)
        info["error"] = str(e)
        return info
    cfg = h.get("config") or {}
    pid = str(h.get("id") or cfg.get("id") or os.path.splitext(filename)[0])
    info.update({
        "id": pid,
        "name": str(h.get("name") or cfg.get("name") or pid),
        "author": str(h.get("author") or ""),
        "description": str(h.get("description") or ""),
        "type": str(h.get("type") or cfg.get("type") or ""),
        "version": str(h.get("version") or ""),
        "config": cfg,
        "image": str(h.get("image") or ""),
        "signature_ok": bool(h.get("signature_ok")),
        "code_required": bool(h.get("code_required")),
    })
    if info["signature_ok"] is False:
        info["error"] = tr("Assinatura inválida (ficheiro alterado ou não oficial).")
    if info["code_required"]:
        code = _licenses.get(pid, "")
        info["licensed"] = bool(code) and check_code(pid, code, h)
    info["active"] = pid in _state.get("active", [])
    return info


def scan() -> list[dict]:
    """Todos os .pipsynth da pasta ext/ (cabeçalhos, sem desencriptar)."""
    load_state()
    d = ext_dir()
    try:
        names = sorted(os.listdir(d), key=str.lower)
    except OSError:
        return []
    order = {t: i for i, t in enumerate(TYPES)}
    out = [_describe(os.path.join(d, fn), fn) for fn in names if fn.lower().endswith(".pipsynth")]
    out.sort(key=lambda i: (order.get(i["type"], 99), i["name"].lower()))
    return out


def find(pid: str) -> dict | None:
    for info in scan():
        if info["id"] == pid:
            return info
    return None


# ------------------------------------------------------------------ ativar / desativar
def init(library=None) -> list[str]:
    """Chamado ao arrancar: lê a pasta ext/ e ativa o que estava ativo. Devolve erros."""
    global _library
    if library is not None:
        _library = library
    load_state()
    ensure_ext_dir()
    errors = []
    for pid in active_ids():
        info = find(pid)
        if info is None:
            _set_active(pid, False)
            continue
        msg = _activate(info)
        if msg:
            errors.append(f"{info['file']}: {msg}")
    return errors


def activate(pid: str) -> str:
    """Ativa um suplemento ("" = ok)."""
    info = find(pid)
    if info is None:
        return tr("Suplemento não encontrado na pasta ext.")
    return _activate(info)


def _activate(info: dict) -> str:
    pid = info["id"]
    if pid in _loaded:
        return ""
    if info.get("error"):
        return info["error"]
    if not info["signature_ok"]:
        return tr("A assinatura de «{name}» é inválida.", name=info["name"])
    if info["code_required"] and not info["licensed"]:
        return tr("«{name}» exige um código de licença.", name=info["name"])
    try:
        files = open_pipsynth(info["path"])
    except InvalidPipsynth as e:
        return str(e)
    except Exception as e:  # noqa: BLE001
        return tr("Não foi possível abrir o suplemento: {e}", e=e)
    t = info["type"]
    try:
        if t == "vocal":
            undo = _act_vocal(info, files)
        elif t == "theme":
            undo = _act_theme(info, files)
        elif t == "sound":
            undo = _act_sound(info, files)
        elif t == "lang":
            undo = _act_lang(info, files)
        else:
            return tr("Tipo de suplemento desconhecido: {t}", t=t or "?")
    except ExtError as e:
        return str(e)
    except KeyError as e:
        return tr("Falta o ficheiro {f} dentro do suplemento.", f=str(e))
    except Exception as e:  # noqa: BLE001
        return tr("Erro ao ativar o suplemento: {e}", e=e)
    _loaded[pid] = {"type": t, "undo": undo}
    _set_active(pid, True)
    return ""


def deactivate(pid: str) -> str:
    """Desativa um suplemento ("" = ok)."""
    entry = _loaded.pop(pid, None)
    if entry:
        try:
            entry["undo"]()
        except Exception as e:  # noqa: BLE001
            _set_active(pid, False)
            return tr("Erro ao desativar: {e}", e=e)
    _set_active(pid, False)
    return ""


def set_license(pid: str, code: str) -> bool:
    """Valida e guarda o código de comprador de um suplemento."""
    info = find(pid)
    if info is None or not info["code_required"] or not info["signature_ok"]:
        return False
    try:
        header = read_header(info["path"])
    except Exception:  # noqa: BLE001
        return False
    if not check_code(pid, code, header):
        return False
    _licenses[pid] = code.strip()
    save_licenses()
    return True


def clear_license(pid: str) -> None:
    if _licenses.pop(pid, None) is not None:
        save_licenses()


def active_count() -> int:
    return len(_loaded)


def is_active(pid: str) -> bool:
    return pid in _loaded


# ------------------------------------------------------------------ aplicação por tipo
def _image_from_header(info: dict) -> str:
    return str(info.get("image") or "")


def _act_vocal(info: dict, files: dict):
    """Suplemento de voz → .chrvoice em ~/.pip_synth/ext_data + entrada na biblioteca."""
    from core import crypto
    files = unwrap_chrvoice(files)   # veio um .chrvoice dentro? abre-o e leva os wavs de dentro
    os.makedirs(EXTRACT_DIR, exist_ok=True)
    out = os.path.join(EXTRACT_DIR, _safe(info["id"]) + ".chrvoice")
    meta = {"name": info["name"], "author": info["author"],
            "description": info["description"], "created": int(time.time())}
    image = _image_from_header(info)
    if image:
        meta["image"] = image
    crypto_ok = False
    try:
        # reescreve só se o suplemento for mais novo que a cópia já extraída (mantém a cache da imagem)
        crypto_ok = (os.path.isfile(out)
                     and os.path.getmtime(out) >= os.path.getmtime(info["path"]))
    except OSError:
        crypto_ok = False
    if not crypto_ok:
        crypto.write_chrvoice(files, out, meta=meta)
    lib = _library
    if lib is not None:
        lib.add(out)

    def undo():
        if lib is not None:
            lib.remove(out)
        try:
            os.remove(out)
        except OSError:
            pass
    return undo


_COLOR_FIELDS = ("bg", "panel", "panel2", "text", "dim", "accent", "accent2", "border",
                 "lcd_bg", "lcd_fg", "roll_bg", "key_white", "key_black", "grid", "playhead")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _act_theme(info: dict, files: dict):
    """Suplemento de tema → theme.json registado em ui/theme.py."""
    from ui import theme as th
    cfg = info["config"]
    fname = cfg.get("file") or "theme.json"
    if fname not in files:
        raise ExtError(tr("Falta o ficheiro {f} dentro do suplemento.", f=fname))
    try:
        data = json.loads(files[fname].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ExtError(tr("O tema {f} não é JSON válido: {e}", f=fname, e=e))
    fields = {f.name for f in dataclasses.fields(th.Theme)}
    kwargs = {k: v for k, v in data.items() if k in fields}
    kwargs["id"] = _engine_id(info)
    kwargs["label"] = info["name"]
    missing = sorted(fields - set(kwargs))
    if missing:
        raise ExtError(tr("Faltam campos no tema: {m}", m=", ".join(missing)))
    bad = [c for c in _COLOR_FIELDS if not _HEX.match(str(kwargs.get(c, "")))]
    if bad:
        raise ExtError(tr("Cores inválidas no tema (querem #rrggbb): {m}", m=", ".join(bad)))
    if not isinstance(kwargs.get("splash"), (list, tuple)) or len(kwargs["splash"]) != 3:
        raise ExtError(tr("O tema precisa de «splash» com 3 cores."))
    kwargs["splash"] = tuple(str(c) for c in kwargs["splash"])
    kwargs["dark"] = bool(kwargs.get("dark"))
    kwargs["row_sat"] = float(kwargs.get("row_sat"))
    kwargs["row_light"] = float(kwargs.get("row_light"))
    try:
        t = th.Theme(**kwargs)
    except TypeError as e:
        raise ExtError(tr("Tema inválido: {e}", e=e))
    th.register(t)

    def undo():
        th.unregister(t.id)
    return undo


def _act_sound(info: dict, files: dict):
    cfg = info["config"]
    kind = (cfg.get("sound") or "").lower()
    if kind == "vocoder":
        return _act_vocoder(info, files, cfg)
    if kind == "resampler":
        return _act_resampler(info, files, cfg)
    raise ExtError(tr("O suplemento tem de dizer «sound=resampler» ou «sound=vocoder» "
                      "no extconfig.txt."))


def _write_files(dest: str, files: dict) -> None:
    """Escreve o zip desencriptado em `dest`, sem sair da pasta (proteção contra «..»)."""
    root = os.path.abspath(dest)
    for rel, data in files.items():
        out = os.path.abspath(os.path.join(root, rel))
        if not out.startswith(root + os.sep) and out != root:
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as f:
            f.write(data)


def _act_vocoder(info: dict, files: dict, cfg: dict):
    """Suplemento «sound=vocoder» → ~/.pip_synth/vocoders/<nome>/ (procurado pelo DiffSinger)."""
    name = _safe(cfg.get("vocoder") or info["id"])
    dest = os.path.join(VOCODER_DIR, name)
    if os.path.isdir(dest):
        shutil.rmtree(dest, ignore_errors=True)
    _write_files(dest, files)

    def undo():
        shutil.rmtree(dest, ignore_errors=True)
    return undo


def _act_resampler(info: dict, files: dict, cfg: dict):
    """Suplemento «sound=resampler» → motor extra em RESAMPLERS (subclasse do externo UTAU)."""
    from core.resamplers import RESAMPLERS, ExternalResampler
    rel = cfg.get("file") or ""
    if rel not in files:
        raise ExtError(tr("Falta o ficheiro {f} dentro do suplemento.", f=rel or "?"))
    rid = _engine_id(info)
    dest_dir = os.path.join(EXTRACT_DIR, _safe(info["id"]))
    if os.path.isdir(dest_dir):
        shutil.rmtree(dest_dir, ignore_errors=True)
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(rel))
    with open(dest, "wb") as f:
        f.write(files[rel])
    hint = tr("O executável do suplemento está em falta (foi desativado?).")

    class ExtResampler(ExternalResampler):
        id = rid
        name = info["name"]
        description = info["description"] or info["name"]
        unavailable_hint = hint
        _ext_path = dest

        @classmethod
        def available(cls) -> bool:
            return os.path.isfile(cls._ext_path)

        def __init__(self, opts: dict):
            super().__init__(dict(opts))     # não escrever de volta no projeto
            self.opts["external_path"] = self._ext_path

        def begin(self):
            self.opts["external_path"] = self._ext_path
            super().begin()

    ExtResampler.__name__ = "ExtResampler"
    RESAMPLERS[rid] = ExtResampler

    def undo():
        RESAMPLERS.pop(rid, None)
        shutil.rmtree(dest_dir, ignore_errors=True)
    return undo


def _parse_aliases(data: bytes, fname: str) -> dict:
    """aliases.txt: «letra = alias» por linha (ou JSON {letra: alias} se for .json)."""
    text = data.decode("utf-8", errors="replace")
    if fname.lower().endswith(".json"):
        try:
            obj = json.loads(text)
        except ValueError as e:
            raise ExtError(tr("O ficheiro {f} não é JSON válido: {e}", f=fname, e=e))
        if not isinstance(obj, dict):
            raise ExtError(tr("O ficheiro {f} tem de ser um objeto JSON.", f=fname))
        return {str(k): str(v) for k, v in obj.items()}
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.search(r"(?:^|\s)#", line)
        if m:
            line = line[:m.start()].strip()
        sep = "=" if "=" in line else (":" if ":" in line else "\t")
        if sep not in line:
            continue
        k, _, v = line.partition(sep)
        if k.strip():
            out[k.strip()] = v.strip()
    return out


def _act_lang(info: dict, files: dict):
    """Suplemento «lang» → phonemizer: reescreve as letras pela tabela e usa o phonemizador base."""
    from dataclasses import replace as _rep
    from core.phonemizers import PHONEMIZERS
    cfg = info["config"]
    base_id = cfg.get("base") or "cv"
    base = PHONEMIZERS.get(base_id)
    if base is None:
        raise ExtError(tr("Phonemizador base desconhecido: {b}", b=base_id))
    fname = cfg.get("aliases") or "aliases.txt"
    mapping = {}
    if fname in files:
        mapping = _parse_aliases(files[fname], fname)
    pid = _engine_id(info)
    nm = info["name"]
    ds = info["description"] or nm

    class ExtPhonemizer(base):
        id = pid
        name = nm
        description = ds
        _map = mapping

        def process(self, notes, spb, bank):
            m = self._map
            if m:
                notes = [_rep(n, lyric=m.get(str(n.lyric).strip(), n.lyric)) for n in notes]
            return super().process(notes, spb, bank)

    ExtPhonemizer.__name__ = "ExtPhonemizer"
    PHONEMIZERS[pid] = ExtPhonemizer

    def undo():
        PHONEMIZERS.pop(pid, None)
    return undo
