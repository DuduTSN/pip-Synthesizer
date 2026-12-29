"""Voicebanks LeapSinger no formato do OpenUtau (character.yaml + leapsinger.yaml + ONNX).

Reconhece qualquer pasta de cantor com «character.yaml» contendo «singer_type: leapsinger».
Estrutura esperada (idêntica ao OpenUtau):
  raiz/
    character.txt / character.yaml (singer_type: leapsinger, image:, etc.)
    leapsinger.yaml                (acoustic, phonemes, vocoder, speaker_json, speaker_id, timing, unvoiced)
    dsdict-ja.yaml / dsdict.yaml   (dicionário G2P opcional)
    leapsinger/acoustic.onnx, phonemes.json, speakers.json
    dsvocoder/vocoder.onnx, vocoder.yaml (NHVSing ou NSF-HiFiGAN)
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading

import numpy as np
from scipy.io import wavfile

from core import cache, pitchcurve as pc
from core.diffsinger import Cancelled, _key_lock, mix_speakers, read_phonemes
from core.i18n import tr
from core.phonemes import cv_from_vcv
from core.phonemizers import kana_to_romaji
from core.synth import SR, midi_to_hz
from core.voicebank import decode_text, parse_config

USER_VOCODERS = os.path.join(os.path.expanduser("~"), ".pip_synth", "vocoders")

HEAD_FRAMES = 10
TAIL_FRAMES = 10
GAP_SEC = 0.35

_REST_TOKENS = {"r", "pau", "sp", "sil", "br", "ap", "ep", "-"}
_SILENCE_PHONEMES = {"", "pau", "SP", "sil", "R", "AP", "br", "EP"}
_DEFAULT_VOWELS = {"a", "i", "u", "e", "o", "A", "I", "U", "E", "O", "N"}
_DEFAULT_UNVOICED = {
    "k", "ky", "s", "sh", "t", "ts", "ch", "ty",
    "h", "hy", "f", "fy", "p", "py",
    "cl", "cl_end", "h_end", "A", "I", "U", "E", "O",
}
_DEFAULT_CONS_MS = {
    "k": 80.0, "ky": 55.0, "g": 55.0, "gy": 45.0,
    "s": 95.0, "sh": 105.0, "z": 65.0, "j": 65.0,
    "t": 65.0, "ts": 105.0, "ch": 90.0, "ty": 55.0,
    "d": 50.0, "dy": 40.0, "n": 45.0, "ny": 45.0,
    "h": 60.0, "hy": 65.0, "f": 75.0, "fy": 55.0,
    "b": 50.0, "by": 40.0, "p": 40.0, "py": 65.0,
    "m": 60.0, "my": 50.0, "y": 45.0, "r": 35.0,
    "ry": 35.0, "w": 40.0, "v": 50.0,
    "cl": 40.0, "GlottalStop": 50.0, "vf": 50.0, "Edge": 45.0,
}

# Prefixos consonantais romaji ordenados do mais longo para o mais curto
_ROMAJI_CONS = (
    "ky", "gy", "sh", "ch", "ts", "ty", "dy", "ny", "hy", "fy", "by", "py", "my", "ry",
    "k", "g", "s", "z", "j", "t", "d", "n", "h", "f", "b", "p", "m", "y", "r", "w", "v",
)
_HINT_RE = re.compile(r"\[([^\]]+)\]\s*$")
_UST_TONE_SUFFIX_RE = re.compile(r"_[A-Ga-g][#b]?\d+$")
_KANA_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")


def _yaml(path: str) -> dict:
    try:
        import yaml
    except ImportError:
        raise RuntimeError(tr("Falta o pacote PyYAML (pip install pyyaml) para ler voicebanks LeapSinger."))
    with open(path, "rb") as f:
        data = yaml.safe_load(decode_text(f.read()))
    return data if isinstance(data, dict) else {}


def is_leapsinger(path: str) -> bool:
    """True se a pasta tiver character.yaml com singer_type: leapsinger."""
    if not os.path.isdir(path):
        return False
    cy = os.path.join(path, "character.yaml")
    if not os.path.isfile(cy):
        return False
    try:
        data = _yaml(cy)
    except Exception:  # noqa: BLE001
        return False
    st = str(data.get("singer_type") or "").strip().lower()
    return st == "leapsinger"


def read_meta(root: str) -> dict:
    meta = {"name": os.path.basename(root.rstrip("/\\")), "author": "", "description": ""}
    cp = os.path.join(root, "character.txt")
    if os.path.isfile(cp):
        try:
            with open(cp, "rb") as f:
                m, _ = parse_config(decode_text(f.read()))
            for k in ("name", "author", "description"):
                if m.get(k):
                    meta[k] = m[k]
        except OSError:
            pass
    cy = os.path.join(root, "character.yaml")
    if os.path.isfile(cy):
        try:
            y = _yaml(cy)
            if y.get("name") and meta["name"] == os.path.basename(root.rstrip("/\\")):
                meta["name"] = str(y["name"])
            if y.get("author") and not meta["author"]:
                meta["author"] = str(y["author"])
            if y.get("description") and not meta["description"]:
                meta["description"] = str(y["description"])
            elif y.get("voice") and not meta["description"]:
                meta["description"] = str(y["voice"])
        except Exception:  # noqa: BLE001
            pass
    return meta


def _compute_phrase_seed(tokens: np.ndarray, durations: np.ndarray, salt: int) -> int:
    h = (17 * 31 + salt) & 0xFFFFFFFF
    for t in tokens:
        h = (h * 31 + int(t)) & 0xFFFFFFFF
    for d in durations:
        h = (h * 31 + int(d)) & 0xFFFFFFFF
    return h


def _seeded_gaussian(length: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.standard_normal(length).astype(np.float32)


def _strip_ust_lyric(raw: str) -> str:
    """Limpa prefixos VCV (?e / a / -) e sufixos de tom (_C3) comuns em ficheiros UST."""
    s = (raw or "").strip()
    if not s:
        return ""
    # Prefixos como «?e R_G3» ou «a い» ou «- か»
    parts = s.split()
    if len(parts) >= 2:
        first = parts[0]
        if first.startswith("?") or first == "-" or (len(first) == 1 and first.lower() in "aiueo"):
            s = " ".join(parts[1:])
        else:
            s = cv_from_vcv(s)
    # Sufixo de tom UTAU tipo «す_C3» ou «R_G3»
    s = _UST_TONE_SUFFIX_RE.sub("", s).strip()
    return s


class LeapSingerBank:
    """Voicebank LeapSinger (formato OpenUtau: character.yaml + leapsinger.yaml + modelos ONNX)."""

    kind = "leapsinger"

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        meta = read_meta(self.root)
        self.name = meta["name"]
        self.author = meta["author"]
        self.description = meta["description"]

        cfg_path = os.path.join(self.root, "leapsinger.yaml")
        self.cfg = _yaml(cfg_path) if os.path.isfile(cfg_path) else {}

        self.sr = int(self.cfg.get("sample_rate", 44100))
        self.hop = int(self.cfg.get("hop_size", 256))
        self.num_mel_bins = int(self.cfg.get("num_mel_bins", 128))
        self.mel_base = str(self.cfg.get("mel_base", "e")).strip().lower() or "e"
        self.default_speaker_id = str(self.cfg.get("speaker_id", "0"))

        self.default_cons_ms = float(self.cfg.get("default_consonant_ms", 60.0))
        self.min_cons_ms = float(self.cfg.get("min_consonant_ms", 15.0))
        self.prev_vowel_keep_ms = float(self.cfg.get("prev_vowel_keep_ms", 40.0))
        self.max_prev_share = float(self.cfg.get("max_prev_share", 0.6))

        raw_cd = self.cfg.get("consonant_durations")
        self.cons_durations: dict[str, float] = (
            {str(k): float(v) for k, v in raw_cd.items()}
            if isinstance(raw_cd, dict)
            else dict(_DEFAULT_CONS_MS)
        )
        raw_lcd = self.cfg.get("lead_consonant_durations")
        self.lead_cons_durations: dict[str, float] = (
            {str(k): float(v) for k, v in raw_lcd.items()}
            if isinstance(raw_lcd, dict)
            else {}
        )
        raw_uv = self.cfg.get("unvoiced_phonemes")
        self.unvoiced: set[str] = (
            {str(p) for p in raw_uv if p}
            if isinstance(raw_uv, list) and raw_uv
            else set(_DEFAULT_UNVOICED)
        )

        self.phonemes: dict[str, int] = self._load_phonemes()
        self.speakers: dict[str, np.ndarray] = self._load_speakers()
        self.dict_entries: dict[str, list[str]] = {}
        self.vowels: set[str] = set(_DEFAULT_VOWELS)
        self._load_dict()

        self.voc_dir: str | None = None
        self.voc_model: str | None = None
        self.voc_sr: int = self.sr
        self.voc_hop: int = self.hop
        self.voc_mel_bins: int = self.num_mel_bins
        self.voc_mel_base: str = self.mel_base
        self._find_vocoder_cfg()

        self._ac = None
        self._voc = None
        self._sig: str | None = None
        self._lock = threading.Lock()

    # --------------------------------------------------------------- ficheiros
    def _path(self, rel: str, *alts: str) -> str | None:
        for cand in (rel, *alts):
            if not cand:
                continue
            p = cand if os.path.isabs(cand) else os.path.join(self.root, cand)
            if os.path.isfile(p):
                return p
        return None

    def _load_phonemes(self) -> dict[str, int]:
        p = self._path(
            str(self.cfg.get("phonemes") or ""),
            "leapsinger/phonemes.json",
            "phonemes.json",
            "leapsinger/phonemes.txt",
            "phonemes.txt",
        )
        if not p:
            return {}
        return read_phonemes(p)

    def _load_speakers(self) -> dict[str, np.ndarray]:
        p = self._path(
            str(self.cfg.get("speaker_json") or ""),
            "leapsinger/speakers.json",
            "speakers.json",
        )
        if not p:
            return {}
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        raw = data.get("speakers") if isinstance(data, dict) and isinstance(data.get("speakers"), dict) else data
        if not isinstance(raw, dict):
            return {}
        out: dict[str, np.ndarray] = {}
        for k, v in raw.items():
            if isinstance(v, list) and v and isinstance(v[0], (int, float)):
                out[str(k)] = np.asarray(v, dtype=np.float32)
        return out

    def speaker_vector(self, spec: str = "") -> np.ndarray | None:
        if not self.speakers:
            return None
        s = (spec or "").strip()
        if not s:
            if self.default_speaker_id in self.speakers:
                return self.speakers[self.default_speaker_id]
            return next(iter(self.speakers.values()))
        if s in self.speakers:
            return self.speakers[s]
        return mix_speakers(self.speakers, s)

    def _load_dict(self):
        cands = []
        if self.cfg.get("dictionary"):
            cands.append(str(self.cfg["dictionary"]))
        for name in ("dsdict-ja.yaml", "dsdict.yaml"):
            if name not in cands:
                cands.append(name)
        for name in cands:
            p = os.path.join(self.root, name)
            if not os.path.isfile(p):
                continue
            try:
                d = _yaml(p)
            except Exception:  # noqa: BLE001
                continue
            for sym in d.get("symbols") or []:
                if isinstance(sym, dict) and sym.get("symbol"):
                    stype = str(sym.get("type") or "").lower()
                    if stype == "vowel":
                        self.vowels.add(str(sym["symbol"]))
            for entry in d.get("entries") or []:
                if not isinstance(entry, dict):
                    continue
                g = str(entry.get("grapheme") or "").strip()
                phs = entry.get("phonemes")
                if g and isinstance(phs, list) and phs:
                    self.dict_entries[g] = [str(x) for x in phs if x]
            break

    def _find_vocoder_cfg(self):
        voc_name = str(self.cfg.get("vocoder") or "dsvocoder").strip() or "dsvocoder"
        search_dirs = [
            os.path.join(self.root, voc_name),
            os.path.join(self.root, "dsvocoder"),
            os.path.join(os.path.dirname(self.root), voc_name),
            os.path.join(USER_VOCODERS, voc_name),
            os.path.join(USER_VOCODERS, "nsf_hifigan"),
        ]
        for d in search_dirs:
            if not os.path.isdir(d):
                continue
            self.voc_dir = d
            vy = os.path.join(d, "vocoder.yaml")
            if os.path.isfile(vy):
                try:
                    vc = _yaml(vy)
                    self.voc_sr = int(vc.get("sample_rate", self.sr))
                    self.voc_hop = int(vc.get("hop_size", self.hop))
                    self.voc_mel_bins = int(vc.get("num_mel_bins", self.num_mel_bins))
                    mb = str(vc.get("mel_base") or self.mel_base).strip().lower()
                    if mb:
                        self.voc_mel_base = mb
                    m = str(vc.get("model") or "vocoder.onnx")
                    mp = os.path.join(d, m)
                    if os.path.isfile(mp):
                        self.voc_model = mp
                except Exception:  # noqa: BLE001
                    pass
            if not self.voc_model:
                onnx_files = sorted(f for f in os.listdir(d) if f.lower().endswith(".onnx"))
                if onnx_files:
                    self.voc_model = os.path.join(d, onnx_files[0])
            if self.voc_model:
                break

    # --------------------------------------------------------------- ONNX
    def _session(self, path: str):
        try:
            import onnxruntime as ort
        except ImportError:
            raise RuntimeError(tr("Falta o pacote onnxruntime (pip install onnxruntime) para usar LeapSinger."))
        avail = ort.get_available_providers()
        prov = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in avail] + ["CPUExecutionProvider"]
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)
        return ort.InferenceSession(path, sess_options=so, providers=prov)

    def _acoustic_path(self) -> str | None:
        return self._path(
            str(self.cfg.get("acoustic") or ""),
            "leapsinger/acoustic.onnx",
            "acoustic.onnx",
        )

    def _vocoder_path(self) -> str | None:
        return self.voc_model if self.voc_model and os.path.isfile(self.voc_model) else None

    def signature(self) -> str:
        if self._sig is None:
            parts = [cache.file_signature(p) if p else "-" for p in (self._acoustic_path(), self._vocoder_path())]
            self._sig = "|".join(parts) + f"|{self.sr}|{self.hop}|{self.default_speaker_id}"
        return self._sig

    def acoustic(self):
        with self._lock:
            if self._ac is None:
                p = self._acoustic_path()
                if not p:
                    raise RuntimeError(tr("O voicebank LeapSinger não tem o modelo acústico (acoustic.onnx)."))
                self._ac = self._session(p)
            return self._ac

    def vocoder(self):
        with self._lock:
            if self._voc is None:
                p = self._vocoder_path()
                if not p:
                    raise RuntimeError(tr("Vocoder LeapSinger não encontrado (dsvocoder/vocoder.onnx)."))
                self._voc = self._session(p)
            return self._voc

    # --------------------------------------------------------------- fonemas
    def resolve_phoneme(self, ph: str) -> str | None:
        if not ph:
            return None
        if not self.phonemes or ph in self.phonemes:
            return ph
        fallbacks = {
            "SP": ("pau",),
            "sil": ("pau",),
            "R": ("pau",),
            "AP": ("br", "pau"),
            "br": ("AP", "pau"),
            "vf": ("GlottalStop", "cl"),
        }.get(ph)
        if fallbacks:
            for fb in fallbacks:
                if fb in self.phonemes:
                    return fb
        low = ph.lower()
        if low != ph and low in self.phonemes:
            return low
        return None

    def tokenize(self, ph: str) -> int:
        if not self.phonemes:
            raise RuntimeError(tr("Vocabulário de fonemas não carregado para o LeapSinger «{name}».", name=self.name))
        if ph in self.phonemes:
            return self.phonemes[ph]
        r = self.resolve_phoneme(ph)
        if r is not None and r in self.phonemes:
            return self.phonemes[r]
        return self.phonemes.get("pau", 0)

    def is_unvoiced(self, ph: str) -> bool:
        return (ph in _SILENCE_PHONEMES) or (ph in self.unvoiced)

    def is_nucleus(self, ph: str) -> bool:
        if not ph or ph.lower() in _REST_TOKENS:
            return False
        return ph in self.vowels

    def cons_duration_ms(self, ph: str, is_lead: bool) -> float:
        if is_lead and ph in self.lead_cons_durations:
            return self.lead_cons_durations[ph]
        if ph in self.cons_durations:
            return self.cons_durations[ph]
        return self.default_cons_ms

    def _validate_list(self, phs: list[str] | None) -> list[str] | None:
        if not phs:
            return None
        out = []
        for p in phs:
            r = self.resolve_phoneme(p)
            if r:
                out.append(r)
        return out or None

    def _query_dict(self, key: str) -> list[str] | None:
        if key in self.dict_entries:
            return self._validate_list(self.dict_entries[key])
        low = key.lower()
        if low != key and low in self.dict_entries:
            return self._validate_list(self.dict_entries[low])
        return None

    def _romanize(self, lyric: str) -> str | None:
        if not lyric or not _KANA_RE.search(lyric):
            return None
        if lyric in ("ん", "ン"):
            return "N"
        if lyric in ("っ", "ッ"):
            return "cl"
        r = kana_to_romaji(lyric)
        return r or None

    def _monophone_g2p(self, romaji: str) -> list[str] | None:
        """Fallback japonês monofone (romaji -> lista de fonemas)."""
        s = romaji.strip()
        if not s:
            return None
        if s in ("N", "n", "nn"):
            return self._validate_list(["N"])
        if s == "cl":
            return self._validate_list(["cl"])
        low = s.lower()
        # Casos especiais Hepburn / Nihon-shiki
        special = {
            "shi": ["sh", "i"], "chi": ["ch", "i"], "tsu": ["ts", "u"],
            "fu": ["f", "u"], "ji": ["j", "i"], "zi": ["j", "i"],
            "ti": ["ch", "i"], "tu": ["ts", "u"], "hu": ["f", "u"],
            "si": ["sh", "i"], "wo": ["o"], "nn": ["N"],
        }
        if low in special:
            return self._validate_list(special[low])
        out: list[str] = []
        i = 0
        while i < len(low):
            if i + 1 < len(low) and low[i] == low[i + 1] and low[i] not in "aiueon":
                out.append("cl")
                i += 1
                continue
            matched = False
            for c in _ROMAJI_CONS:
                if low.startswith(c, i):
                    if c == "n" and (i + 1 == len(low) or low[i + 1] not in "aiueoy"):
                        out.append("N")
                    else:
                        out.append(c)
                    i += len(c)
                    matched = True
                    break
            if matched:
                continue
            ch = low[i]
            if ch in "aiueo":
                out.append(ch)
                i += 1
            else:
                i += 1
        return self._validate_list(out)

    def phonemize(self, lyric: str, explicit_phonemes: str = "", prev_phs: list[str] | None = None) -> tuple[list[str], bool]:
        """Devolve (lista_de_fonemas, is_rest). Devolve ([], False) se não reconhecer."""
        # 1. Fonemas explícitos na nota (ou vindos do user_dict via engine.effective)
        if explicit_phonemes and explicit_phonemes.strip():
            parts = explicit_phonemes.strip().split()
            if len(parts) == 1 and parts[0].lower() in _REST_TOKENS:
                return [], True
            res = self._validate_list(parts)
            if res:
                return res, False

        raw = (lyric or "").strip()
        if not raw:
            return [], True

        # 2. Dica fonética explícita tipo «あ[k a]»
        m = _HINT_RE.search(raw)
        if m:
            hint_parts = m.group(1).strip().split()
            res = self._validate_list(hint_parts)
            if res:
                return res, False

        cleaned = _strip_ust_lyric(raw)
        if not cleaned:
            return [], True

        # 3. Marcador de prolongamento («ー» ou «-») repete o último fonema da nota anterior
        if cleaned in ("ー", "-"):
            if prev_phs:
                return [prev_phs[-1]], False
            return [], True

        # 4. Pausas explícitas
        if cleaned.lower() in _REST_TOKENS:
            return [], True

        # 5. Candidatos: exato e sem dígitos finais (ex.: «く2» -> «く»)
        stripped = cleaned.rstrip("0123456789")
        cands = [cleaned, stripped] if stripped and stripped != cleaned else [cleaned]

        for cand in cands:
            rom = self._romanize(cand)
            # Dicionário do voicebank (dsdict-ja.yaml / dsdict.yaml)
            for q in (cand, rom):
                if q:
                    hit = self._query_dict(q)
                    if hit:
                        return hit, False
            # Fallback monofone japonês
            if rom:
                hit = self._monophone_g2p(rom)
                if hit:
                    return hit, False
            # Fonema direto no vocabulário do modelo
            direct = self.resolve_phoneme(cand)
            if direct and direct in self.phonemes:
                return [direct], False
            # Fallback monofone para romaji escrito diretamente na letra (ex.: «sa», «ku», «ra»)
            if re.fullmatch(r"[A-Za-z]+", cand):
                hit = self._monophone_g2p(cand)
                if hit:
                    return hit, False

        # 6. Fonemas separados por espaço na própria letra
        if " " in cleaned:
            res = self._validate_list(cleaned.split())
            if res:
                return res, False

        return [], False


# ------------------------------------------------------------------ planeamento
def _split_phrases(items: list[dict]) -> list[list[dict]]:
    phrases: list[list[dict]] = []
    for it in items:
        if not phrases or it["s"] - phrases[-1][-1]["e"] >= GAP_SEC or it["after_rest"]:
            phrases.append([it])
        else:
            phrases[-1].append(it)
    return phrases


def _f0_curve(ph: list[dict], segs: list[tuple[float, int]], t0: float, T: int, ft: float,
              spb: float, opts: dict, pitch) -> np.ndarray:
    tf = t0 + (np.arange(T) + 0.5) * ft
    starts = np.array([s for s, _ in segs], dtype=np.float64)
    midis = np.array([m for _, m in segs], dtype=np.float64)
    semi = midis[np.clip(np.searchsorted(starts, tf, side="right") - 1, 0, len(midis) - 1)]

    wd = int(round(float(opts.get("portamento_ms", 60)) / (ft * 1000.0)))
    if wd > 1:
        k = max(wd // 2, 1)
        for _ in range(2):
            semi = np.convolve(np.pad(semi, (k // 2, k - 1 - k // 2), mode="edge"),
                               np.ones(k) / k, mode="valid")

    depth = float(opts.get("vibrato_depth", 0)) / 100.0
    if depth > 0:
        delay = float(opts.get("vibrato_delay_ms", 250)) / 1000.0
        rate = float(opts.get("vibrato_rate", 5.5))
        for it in ph:
            a = max(int((it["s"] - t0) / ft), 0)
            b = min(int((it["e"] - t0) / ft), T)
            if b > a:
                tt = (np.arange(a, b) - a) * ft
                amp = np.clip((tt - delay) / 0.25, 0.0, 1.0)
                semi[a:b] += depth * amp * np.sin(2.0 * np.pi * rate * np.maximum(tt - delay, 0.0))

    if pitch:
        semi = semi + pc.sample(pitch, tf / spb) / 100.0

    hz = midi_to_hz(semi)
    hz = np.where(np.isfinite(hz) & (hz > 0.0), hz, 220.0)
    return np.clip(hz, 30.0, 1600.0).astype(np.float32)


def _build_phrase_segments(bank: LeapSingerBank, ph: list[dict], ft: float) -> tuple[float, list[tuple[str, int]], list[tuple[float, int]]]:
    """Calcula os segmentos (fonema, n_frames) com a regra LEAP JA (vogal no tempo, consoantes antes)."""
    # 1. Posições temporais (em segundos) de cada fonema por nota
    raw_events: list[tuple[float, str, int, float | None]] = []  # (start_s, phoneme, midi, hard_end_s)
    prev_it = None
    for idx, it in enumerate(ph):
        phs = it["phs"]
        cons_mult = float(it.get("cons", 1.0))
        onset = 0
        while onset < len(phs) and not bank.is_nucleus(phs[onset]):
            onset += 1
        if onset == len(phs):
            onset = 0

        note_s = it["s"]
        note_e = it["e"]
        note_dur = max(note_e - note_s, ft)

        if onset > 0:
            is_lead = (idx == 0) or it["after_rest"] or (prev_it is None)
            lens_ms = [bank.cons_duration_ms(phs[i], is_lead) * cons_mult for i in range(onset)]
            total_ms = sum(lens_ms)
            if not is_lead and prev_it is not None:
                prev_ms = max(0.0, (prev_it["e"] - prev_it["s"]) * 1000.0)
                gap_ms = max(0.0, (note_s - prev_it["e"]) * 1000.0)
                into_prev = max(0.0, min(prev_ms * bank.max_prev_share, prev_ms - bank.prev_vowel_keep_ms))
                avail = gap_ms + into_prev
                if total_ms > avail and total_ms > 0.0:
                    target = max(avail, min(total_ms, bank.min_cons_ms * onset))
                    scale = target / total_ms
                    lens_ms = [x * scale for x in lens_ms]
                    total_ms = sum(lens_ms)
            cur_s = note_s - total_ms / 1000.0
            for i in range(onset):
                raw_events.append((cur_s, phs[i], it["midi"], None))
                cur_s += lens_ms[i] / 1000.0

        after = len(phs) - onset - 1
        # Núcleo exatamente no início da nota
        raw_events.append((note_s, phs[onset], it["midi"], note_e if after == 0 else None))

        # Coda (raro em japonês), distribuída dentro da nota
        if after > 0:
            for k in range(1, after + 1):
                raw_events.append((
                    note_s + note_dur * k / (after + 1),
                    phs[onset + k],
                    it["midi"],
                    note_e if k == after else None,
                ))

        prev_it = it

    # 2. Intervalos [start_s, end_s] sem sobreposição e com pausas entre notas separadas
    phrase_start = raw_events[0][0]
    phrase_end = ph[-1]["e"]
    timed: list[tuple[float, float, str, int]] = []
    for i, (ev_s, sym, midi, hard_end) in enumerate(raw_events):
        next_s = raw_events[i + 1][0] if i + 1 < len(raw_events) else phrase_end
        limit_e = min(hard_end, next_s) if hard_end is not None else next_s
        ev_e = max(ev_s + ft, limit_e)
        timed.append((ev_s, ev_e, sym, midi))

    # 3. Quantização cumulativa em frames (sem acumulação de erro) + padding HEAD/TAIL
    segments: list[tuple[str, int]] = [("pau", HEAD_FRAMES)]
    segs_pitch: list[tuple[float, int]] = []
    prev_frame_end = 0
    for ev_s, ev_e, sym, midi in timed:
        sf = int(round((ev_s - phrase_start) / ft))
        ef = int(round((ev_e - phrase_start) / ft))
        if sf > prev_frame_end:
            segments.append(("pau", sf - prev_frame_end))
            prev_frame_end = sf
        df = max(1, ef - prev_frame_end)
        segments.append((sym, df))
        segs_pitch.append((ev_s, midi))
        prev_frame_end += df

    segments.append(("pau", TAIL_FRAMES))
    t0 = phrase_start - HEAD_FRAMES * ft
    return t0, segments, segs_pitch


def _phrase_key(bank: LeapSingerBank, toks: np.ndarray, durs: np.ndarray, f0: np.ndarray,
                uv: np.ndarray, spk_spec: str) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(f"ls2|{bank.signature()}|{spk_spec}|".encode("utf-8"))
    h.update(toks.tobytes())
    h.update(durs.tobytes())
    h.update(np.round(f0, 2).astype(np.float32).tobytes())
    h.update(uv.tobytes())
    return "ls_" + h.hexdigest()


def plan_phrases(bank: LeapSingerBank, notes, tempo: float, opts: dict, pitch=None):
    """Divide as notas em frases e calcula tokens, durações, f0, uv e chaves de cache."""
    spb = 60.0 / max(float(tempo), 1e-6)
    ft = bank.hop / float(bank.sr)
    spk_spec = str(opts.get("ls_speaker") or "").strip()

    items: list[dict] = []
    missing: set[str] = set()
    prev_phs: list[str] | None = None
    saw_rest = False

    for n in sorted(notes, key=lambda x: x.start):
        phs, is_rest = bank.phonemize(n.lyric, getattr(n, "phonemes", "") or "", prev_phs)
        if is_rest:
            saw_rest = True
            prev_phs = None
            continue
        if not phs:
            missing.add((n.lyric or "").strip())
            saw_rest = True
            prev_phs = None
            continue
        items.append({
            "s": n.start * spb,
            "e": n.end * spb,
            "midi": int(n.pitch),
            "phs": phs,
            "cons": float(getattr(n, "cons", 1.0)),
            "after_rest": saw_rest,
        })
        prev_phs = phs
        saw_rest = False

    plans: list[dict] = []
    for ph in _split_phrases(items):
        t0, segments, segs_pitch = _build_phrase_segments(bank, ph, ft)
        toks = np.array([bank.tokenize(sym) for sym, _ in segments], dtype=np.int64)
        durs = np.array([dur for _, dur in segments], dtype=np.int64)
        total_frames = int(durs.sum())
        if total_frames <= 0:
            continue

        uv = np.zeros(total_frames, dtype=np.float32)
        idx = 0
        for sym, dur in segments:
            if bank.is_unvoiced(sym):
                uv[idx:idx + dur] = 1.0
            idx += dur

        f0 = _f0_curve(ph, segs_pitch, t0, total_frames, ft, spb, opts, pitch)
        key = _phrase_key(bank, toks, durs, f0, uv, spk_spec)
        plans.append({
            "t0": t0,
            "end": t0 + total_frames * ft,
            "toks": toks,
            "durs": durs,
            "f0": f0,
            "uv": uv,
            "spk_spec": spk_spec,
            "key": key,
        })
    return plans, missing


# ------------------------------------------------------------------ inferência
def _resample_if_needed(wave: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(wave) == 0:
        return wave.astype(np.float32, copy=False)
    from scipy.signal import resample_poly
    g = math.gcd(src_sr, dst_sr)
    return resample_poly(wave.astype(np.float64), dst_sr // g, src_sr // g).astype(np.float32)


def _infer(bank: LeapSingerBank, toks: np.ndarray, durs: np.ndarray, f0: np.ndarray,
           uv: np.ndarray, spk_spec: str) -> np.ndarray:
    ac = bank.acoustic()
    voc = bank.vocoder()
    total_frames = int(len(f0))

    ac_names = {inp.name for inp in ac.get_inputs()}
    ac_feed: dict[str, np.ndarray] = {
        "tokens": toks.reshape(1, -1).astype(np.int64),
        "durations": durs.reshape(1, -1).astype(np.int64),
        "f0": f0.reshape(1, -1).astype(np.float32),
    }
    if "spk_embed" in ac_names:
        spk = bank.speaker_vector(spk_spec)
        if spk is not None:
            ac_feed["spk_embed"] = spk.reshape(1, -1).astype(np.float32)
    if "exc_noise" in ac_names:
        seed = _compute_phrase_seed(toks, durs, 1)
        ac_feed["exc_noise"] = _seeded_gaussian(total_frames * bank.hop, seed).reshape(1, -1)
    if "x0_loggain" in ac_names:
        ac_feed["x0_loggain"] = np.zeros((1, total_frames), dtype=np.float32)

    with bank._lock:
        mel = np.asarray(ac.run(None, ac_feed)[0], dtype=np.float32)

    # [1, C, T] -> [1, T, C] se necessário
    if mel.ndim == 3 and mel.shape[1] == bank.num_mel_bins and mel.shape[2] != bank.num_mel_bins:
        mel = np.transpose(mel, (0, 2, 1)).copy()

    # Converte base logarítmica do mel se acústico e vocoder diferirem
    if bank.mel_base != bank.voc_mel_base:
        if bank.voc_mel_base == "e" and bank.mel_base == "10":
            mel = mel * np.float32(2.3025851)
        elif bank.voc_mel_base == "10" and bank.mel_base == "e":
            mel = mel * np.float32(0.43429448)

    voc_names = {inp.name for inp in voc.get_inputs()}
    voc_feed: dict[str, np.ndarray] = {"mel": mel}
    if "uv" in voc_names:
        voc_feed["f0"] = f0.reshape(1, 1, total_frames).astype(np.float32)
        voc_feed["uv"] = uv.reshape(1, 1, total_frames).astype(np.float32)
        if "noise" in voc_names:
            seed = _compute_phrase_seed(toks, durs, 2)
            voc_feed["noise"] = _seeded_gaussian(total_frames * bank.voc_hop, seed).reshape(
                1, 1, total_frames, bank.voc_hop
            )
    else:
        voc_feed["f0"] = f0.reshape(1, total_frames).astype(np.float32)

    with bank._lock:
        out_names = [o.name for o in voc.get_outputs()]
        outs = voc.run(None, voc_feed)

    if "waveform" in out_names:
        wave = outs[out_names.index("waveform")]
    else:
        wave = outs[0]
    wave = np.asarray(wave, dtype=np.float32).reshape(-1)
    wave = np.nan_to_num(wave, nan=0.0, posinf=0.0, neginf=0.0)
    return _resample_if_needed(wave, bank.voc_sr, SR)


# ------------------------------------------------------------------ cache & render
def _cache_get(path: str):
    if os.path.isfile(path) and os.path.getsize(path) > 100:
        try:
            _, y = wavfile.read(path)
            if y.dtype == np.float32 and y.ndim == 1 and len(y) > 4:
                cache.touch(path)
                return y.copy()
        except Exception:  # noqa: BLE001
            pass
    return None


def _cache_put(path: str, wave: np.ndarray):
    try:
        cache.ensure_dir()
        part = f"{path[:-4]}.{os.getpid()}.{threading.get_ident()}.part"
        wavfile.write(part, SR, wave.astype(np.float32))
        os.replace(part, path)
    except OSError:
        pass


def phrase_wave(bank: LeapSingerBank, plan: dict, opts: dict, cancel=None):
    path = cache.path_for(plan["key"]) if opts.get("use_cache", True) else None
    if path:
        y = _cache_get(path)
        if y is not None:
            return y, True
    with _key_lock(plan["key"]):
        if path:
            y = _cache_get(path)
            if y is not None:
                return y, True
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        wave = _infer(bank, plan["toks"], plan["durs"], plan["f0"], plan["uv"], plan["spk_spec"])
        if path:
            _cache_put(path, wave)
    return wave, False


def pending_phrases(bank: LeapSingerBank, notes, tempo: float, opts: dict, pitch=None) -> tuple[int, int]:
    plans, _ = plan_phrases(bank, notes, tempo, opts, pitch)
    if not opts.get("use_cache", True):
        return len(plans), len(plans)
    miss = sum(1 for p in plans if not os.path.isfile(cache.path_for(p["key"])))
    return miss, len(plans)


def render_notes(bank: LeapSingerBank, notes, tempo: float, opts: dict, progress=None, pitch=None,
                 cancel=None, from_sec: float = 0.0, skip_earlier: bool = True, collect: bool = True):
    """Sintetiza uma faixa com LeapSinger, frase a frase, com cache em disco."""
    plans, missing = plan_phrases(bank, notes, tempo, opts, pitch)
    if not plans:
        return (np.zeros(SR // 2, dtype=np.float32) if collect else None), missing

    ahead = sorted((p for p in plans if p["end"] >= from_sec), key=lambda p: p["t0"])
    behind = sorted((p for p in plans if p["end"] < from_sec), key=lambda p: p["t0"])
    todo = ahead if skip_earlier else ahead + behind

    until = opts.get("_prerender_until")
    if until is not None and not collect:
        todo = [p for p in todo if p["t0"] <= float(until)]
    budget = opts.get("_prerender_budget")

    out = np.zeros(int((max(p["end"] for p in plans) + 0.5) * SR), dtype=np.float32) if collect else None
    low = bool(opts.get("_low_priority"))

    for k, p in enumerate(todo):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if budget is not None and int(opts.get("_prerender_done", 0)) >= int(budget):
            opts["_prerender_more"] = True
            break
        if progress:
            progress(k, len(todo))
        w, from_cache = phrase_wave(bank, p, opts, cancel)
        if not from_cache and budget is not None:
            opts["_prerender_done"] = int(opts.get("_prerender_done", 0)) + 1
        if low and not from_cache:
            import time
            time.sleep(0.03)
        if not collect:
            continue
        s = int(round(p["t0"] * SR))
        a = max(0, -s)
        w = w[a:]
        n = int(0.005 * SR)
        if len(w) > 2 * n:
            w = w.copy()
            w[:n] *= np.linspace(0, 1, n)
            w[-n:] *= np.linspace(1, 0, n)
        seg = w[:max(len(out) - (s + a), 0)]
        out[s + a:s + a + len(seg)] += seg
    else:
        if until is not None and not collect and any(p["t0"] > float(until) for p in plans):
            opts["_prerender_more"] = True

    if progress:
        progress(len(todo), len(todo))
    return out, missing
