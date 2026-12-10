"""Suporte (experimental) a DiffSinger no formato do OpenUtau: modelo acústico ONNX + vocoder NSF-HiFiGAN.

Pasta de voicebank DiffSinger: dsconfig.yaml (+ phonemes.txt/json, dsdict.yaml, acoustic.onnx e o vocoder).
Fluxo: letras → fonemas (phonemizer japonês) → durações em frames → f0 → modelo acústico (mel) → vocoder.
Os nomes das entradas dos modelos são lidos do próprio ONNX, por isso aceita as variantes mais comuns
(tokens/durations/f0, speedup|steps|depth, gender/velocity/energy/…, languages, spk_embed).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading

import numpy as np
from scipy.io import wavfile

from core import cache
from core import pitchcurve as pc
from core.i18n import tr
from core.dsvariance import Variance
from core.phonemizers import candidates
from core.synth import SR, midi_to_hz
from core.voicebank import decode_text, find_dir_image, parse_config

HEAD, TAIL = 0.10, 0.10          # silêncio (SP) antes/depois de cada frase, em s
CONS_DUR = 0.07                  # duração de cada consoante antes do início da nota, em s
MAX_CONS = 0.12                  # nenhuma consoante dura mais do que isto (s), mesmo que o modelo de duração a alongue
MAX_LEAD = 0.30                  # o conjunto das consoantes de entrada de uma sílaba não passa disto (s)
PHRASE_GAP = 0.6                 # pausa (s) a partir da qual a frase é cortada em duas
MAX_PHRASE = 14.0                # frases mais longas (s) são cortadas na primeira pausa curta, para renderizar por partes
USER_VOCODERS = os.path.join(os.path.expanduser("~"), ".pip_synth", "vocoders")
_VOWELS = set("aiueo")


def _lead_cap(dist: float, min_vowel: float) -> float:
    """Máximo (s) que as consoantes de entrada de uma sílaba podem ocupar antes da nota, sendo dist = distância
    (s) entre o início da nota anterior e o desta. Garante à vogal anterior pelo menos min_vowel, sem nunca deixar
    a consoante a menos de um quarto da distância nem a mais de metade (min_vowel = 0 dá o comportamento antigo)."""
    dist = max(dist, 0.0)
    return min(0.5 * dist, max(dist - max(min_vowel, 0.0), 0.25 * dist))
# vogais de outros conjuntos de fonemas (ARPAbet em minúsculas e símbolos IPA), para quando o dsdict não diz os tipos
_VOWEL_SYMS = {"aa", "ae", "ah", "ao", "aw", "ax", "axr", "ay", "eh", "er", "ey", "ih", "ix", "iy", "ow", "oy",
                "uh", "uw", "ux"}
_IPA_VOWELS = set("ɑæʌɔəɛɝɚɪʊɐɯøœɜɒɨʉ")
_ALIASES = {"SP": ["SP", "sil", "pau", "SIL"], "AP": ["AP"], "N": ["N", "n", "ng"], "cl": ["cl", "q", "?"],
            "sh": ["sh", "S"], "ch": ["ch", "tS", "c"], "j": ["j", "dZ", "zh"], "y": ["y", "j"], "ts": ["ts"]}
_CONS = ["ch", "sh", "ts", "ky", "gy", "ny", "hy", "by", "py", "my", "ry", "dy", "ty", "fy", "k", "g", "s", "z",
         "t", "d", "n", "h", "b", "p", "m", "y", "r", "w", "f", "j", "v"]


class Cancelled(Exception):
    """A renderização foi cancelada (o projeto mudou ou o utilizador carregou em play)."""


_plan_lock = threading.Lock()          # o planeamento mexe em bank.lang: um de cada vez
_inflight: dict[str, threading.Lock] = {}
_inflight_mu = threading.Lock()


def _key_lock(key: str) -> threading.Lock:
    """Uma frase só é calculada por uma thread de cada vez (as outras esperam e leem da cache)."""
    with _inflight_mu:
        return _inflight.setdefault(key, threading.Lock())


def is_diffsinger(path: str) -> bool:
    return os.path.isfile(os.path.join(path, "dsconfig.yaml"))


def _yaml(path: str):
    try:
        import yaml
    except ImportError:
        raise RuntimeError(tr("Falta o pacote PyYAML (pip install pyyaml) para ler voicebanks DiffSinger."))
    with open(path, "rb") as f:
        return yaml.safe_load(decode_text(f.read())) or {}


def read_meta(root: str) -> dict:
    meta = {"name": os.path.basename(root.rstrip("/\\")), "author": "", "description": ""}
    cp = os.path.join(root, "character.txt")
    if os.path.isfile(cp):
        with open(cp, "rb") as f:
            m, _ = parse_config(decode_text(f.read()))
        for k in ("name", "author", "description"):
            if m.get(k):
                meta[k] = m[k]
    return meta


def _np_dtype(onnx_type: str):
    t = onnx_type.lower()
    if "int64" in t:
        return np.int64
    if "int32" in t:
        return np.int32
    if "double" in t:
        return np.float64
    if "bool" in t:
        return np.bool_
    return np.float32


def read_phonemes(p: str) -> dict[str, int]:
    """phonemes.json ({símbolo: id}) ou phonemes.txt (um símbolo por linha, ou «símbolo id»)."""
    if p.endswith(".json"):
        with open(p, "r", encoding="utf-8") as f:
            return {str(k): int(v) for k, v in json.load(f).items()}
    ids = {}
    with open(p, "rb") as f:
        for i, line in enumerate(decode_text(f.read()).splitlines()):
            parts = line.split()
            if len(parts) == 1:
                ids[parts[0]] = len(ids)
            elif len(parts) >= 2 and parts[-1].lstrip("-").isdigit():
                ids[parts[0]] = int(parts[-1])
    return ids


def mix_speakers(speakers: dict, spec: str):
    """Mistura de speakers: «nome», «nome:0.5, outro:0.5» ou índices («0:1, 1:0.3»). Vazio = o primeiro."""
    names = list(speakers)
    weights: dict[str, float] = {}
    spec = (spec or "").strip()
    if not spec:
        weights[names[0]] = 1.0
    for part in [p for p in spec.split(",") if p.strip()]:
        n, _, w = part.partition(":")
        n = n.strip()
        key = next((k for k in names if k.lower() == n.lower()), None)
        if key is None and n.isdigit() and int(n) < len(names):
            key = names[int(n)]
        if key is None:
            raise RuntimeError(tr("O speaker «{n}» não existe. Disponíveis: {all}", n=n, all=", ".join(names)))
        weights[key] = float(w) if w.strip() else 1.0
    return sum(speakers[k] * w for k, w in weights.items()).astype(np.float32)


class DiffSingerBank:
    """Voicebank DiffSinger carregado de uma pasta (os modelos ONNX só são abertos quando preciso)."""
    kind = "diffsinger"

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self.cfg = _yaml(os.path.join(self.root, "dsconfig.yaml"))
        meta = read_meta(self.root)
        self.meta = meta
        self.name = meta["name"]
        self.image = find_dir_image(self.root)
        self.entries: dict = {}                     # compatibilidade com a interface (não usado)
        self.ids = self._load_phonemes()
        self.dict, self.types = self._load_dict()
        self.languages = self._load_languages()
        self.auto_lang = self._pick_lang()
        self.lang = self.auto_lang
        self.speakers = self._load_speakers()
        self._ac = self._voc = None
        self._lock = threading.RLock()
        self._sig = None
        self.sr, self.hop = SR, 512
        self._find_vocoder_cfg()
        self.var = Variance(self)                   # modelos de variância opcionais (dsdur/dspitch/dsvariance)

    # ----------------------------------------------------------- ficheiros
    def _path(self, rel: str, *alts: str) -> str | None:
        for r in (rel,) + alts:
            if not r:
                continue
            for base in (self.root, os.path.join(self.root, "dsmain")):
                p = os.path.join(base, r)
                if os.path.isfile(p):
                    return p
        return None

    def _load_phonemes(self) -> dict[str, int]:
        p = self._path(str(self.cfg.get("phonemes", "")), "phonemes.json", "phonemes.txt")
        if not p:
            raise RuntimeError(tr("O voicebank DiffSinger não tem phonemes.txt/json."))
        return read_phonemes(p)

    def _load_dict(self):
        words: dict[str, list[str]] = {}
        types: dict[str, str] = {}
        p = self._path("dsdict.yaml", "dsdict-ja.yaml")
        if p:
            d = _yaml(p)
            for e in d.get("entries", []) or []:
                if "grapheme" in e and e.get("phonemes"):
                    words[str(e["grapheme"])] = [str(x) for x in e["phonemes"]]
            for s in d.get("symbols", []) or []:
                if "symbol" in s:
                    types[str(s["symbol"])] = str(s.get("type", ""))
        return words, types

    def _load_languages(self) -> dict[str, int]:
        p = self._path(str(self.cfg.get("languages", "")), "languages.json")
        if p:
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return {str(k): int(v) for k, v in json.load(f).items()}
            except (OSError, ValueError):
                pass
        return {}

    def _pick_lang(self) -> str:
        """Língua por omissão: «ja» se o modelo a tiver; senão a de menor id (ou o prefixo dos fonemas)."""
        prefixes = {k.split("/")[0] for k in self.ids if "/" in k}
        langs = set(self.languages) | prefixes
        if not langs or "ja" in langs:
            return "ja"
        if self.languages:
            return min(self.languages, key=lambda k: self.languages[k])
        return sorted(langs)[0]

    def _load_speakers(self) -> dict[str, np.ndarray]:
        """Embeddings de speaker (.emb, float32) listados no dsconfig («speakers»), como no OpenUtau."""
        out: dict[str, np.ndarray] = {}
        for s in self.cfg.get("speakers") or []:
            s = str(s)
            for rel in (s + ".emb", s):
                p = self._path(rel)
                if p:
                    out[os.path.basename(s)] = np.fromfile(p, dtype="<f4")
                    break
        if not out:   # sem lista no dsconfig: usa os .emb que existirem no voicebank
            for dp, _, fns in os.walk(self.root):
                for fn in sorted(fns):
                    if fn.lower().endswith(".emb"):
                        out[fn[:-4]] = np.fromfile(os.path.join(dp, fn), dtype="<f4")
        return out

    def speaker_vector(self, spec: str):
        """Mistura de speakers do modelo acústico (ver mix_speakers). None se o modelo não tiver speakers."""
        if not self.speakers:
            return None
        return mix_speakers(self.speakers, spec)

    def _vocoder_dir(self) -> str | None:
        """Pasta do vocoder que o voicebank pede no dsconfig («vocoder:»).

        O nome tem de coincidir: um voicebank treinado com um vocoder recebe mels que só esse vocoder sabe
        converter em áudio. Só se não houver nenhum com esse nome é que se usa o genérico «nsf_hifigan»
        (e fica registado em self.voc_note, para a interface/diagnóstico avisar)."""
        name = str(self.cfg.get("vocoder", "") or "")
        self.voc_note = ""
        bases = [self.root, os.path.join(self.root, "dsvocoder"), os.path.dirname(self.root),
                 os.path.join(os.path.dirname(self.root), "dsvocoder"), USER_VOCODERS]

        def has_onnx(d):
            return os.path.isdir(d) and any(f.endswith(".onnx") for f in os.listdir(d))

        if name:
            for b in bases:
                d = os.path.join(b, name)
                if has_onnx(d):
                    return d
        for b in bases:
            d = os.path.join(b, "nsf_hifigan")
            if has_onnx(d):
                if name and name != "nsf_hifigan":
                    self.voc_note = tr("O voicebank pede o vocoder «{a}», que não foi encontrado; foi usado «{b}» "
                                       "e o som pode sair distorcido.", a=name, b=d)
                return d
        for dp, _, fns in os.walk(self.root):   # qualquer pasta com um vocoder.yaml
            if "vocoder.yaml" in fns:
                return dp
        return None

    def _find_vocoder_cfg(self):
        d = self._vocoder_dir()
        self.voc_dir = d
        self.voc_ln = False
        if not d:
            return
        for fn in ("vocoder.yaml", "config.json"):
            p = os.path.join(d, fn)
            if os.path.isfile(p):
                try:
                    c = _yaml(p) if fn.endswith(".yaml") else json.load(open(p, "r", encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                self.sr = int(c.get("sample_rate") or c.get("sampling_rate") or self.sr)
                self.hop = int(c.get("hop_size") or self.hop)
                if c.get("model"):
                    self.voc_model = os.path.join(d, str(c["model"]))
                mb = str(c.get("mel_base", "") or "").lower()
                nm = os.path.basename(d).lower()
                # vocoders recentes (2024.02, pc_nsf_hifigan 2025.02) recebem mel em log natural; os antigos, em log10
                self.voc_ln = (mb == "e") if mb else any(t in nm for t in ("pc_nsf", "2024", "2025"))
                break

    # --------------------------------------------------------------- ONNX
    def _session(self, path: str):
        try:
            import onnxruntime as ort
        except ImportError:
            raise RuntimeError(tr("Falta o pacote onnxruntime (pip install onnxruntime) para usar DiffSinger."))
        avail = ort.get_available_providers()
        prov = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if p in avail] + ["CPUExecutionProvider"]
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, (os.cpu_count() or 2) - 1)   # deixa um núcleo livre para a interface
        return ort.InferenceSession(path, sess_options=so, providers=prov)

    def _acoustic_path(self) -> str | None:
        return self._path(str(self.cfg.get("acoustic", "")), "acoustic.onnx")

    def _vocoder_path(self) -> str | None:
        p = getattr(self, "voc_model", None)
        if not p and self.voc_dir:
            onnx = sorted(f for f in os.listdir(self.voc_dir) if f.endswith(".onnx"))
            p = os.path.join(self.voc_dir, onnx[0]) if onnx else None
        return p if p and os.path.isfile(p) else None

    def signature(self) -> str:
        """Identifica os modelos (caminho+data+tamanho): faz parte da chave da cache de frases."""
        if self._sig is None:
            parts = [cache.file_signature(p) if p else "-" for p in (self._acoustic_path(), self._vocoder_path())]
            self._sig = "|".join(parts) + f"|{self.sr}|{self.hop}"
        return self._sig

    def acoustic(self):
        with self._lock:
            if self._ac is None:
                p = self._acoustic_path()
                if not p:
                    raise RuntimeError(tr("O voicebank DiffSinger não tem o modelo acústico (acoustic.onnx)."))
                self._ac = self._session(p)
            return self._ac

    def vocoder(self):
        with self._lock:
            if self._voc is None:
                p = self._vocoder_path()
                if not p:
                    raise RuntimeError(tr("Vocoder não encontrado. Ponha a pasta «{n}» (NSF-HiFiGAN) junto do "
                                          "voicebank, em «dsvocoder», ou em {u}.",
                                          n=self.cfg.get("vocoder") or "nsf_hifigan", u=USER_VOCODERS))
                self._voc = self._session(p)
            return self._voc

    # ------------------------------------------------------- fonemas (ja)
    def resolve(self, sym: str) -> str | None:
        """Nome do símbolo tal como existe no phonemes.txt do modelo (com ou sem prefixo de língua)."""
        for c in _ALIASES.get(sym, [sym]):
            for cand in (c, f"{self.lang}/{c}", c.lower(), f"{self.lang}/{c.lower()}", c.upper(),
                         f"{self.lang}/{c.upper()}"):
                if cand in self.ids:
                    return cand
        return None

    def is_cons(self, sym: str) -> bool:
        base = sym.split("/")[-1]
        if base in ("N", "cl", "SP", "AP"):
            return False
        t = self.types.get(sym) or self.types.get(base)
        if t:
            # o dsdict.yaml do OpenUtau classifica cada símbolo como «vowel», «stop», «affricate», «fricative»,
            # «aspirate», «liquid», «nasal», «semivowel»…: tudo o que não é vogal é consoante (antes só
            # «consonant» contava, e com estes dicionários nenhuma consoante era reconhecida: a consoante
            # ficava dentro do corpo da sílaba e ocupava metade da nota)
            return t.strip().lower() not in ("vowel", "vowels", "v")
        b = re.sub(r"\d+$", "", base).lower()        # «AH0» → «ah»
        if b in _VOWEL_SYMS or any(ch in _IPA_VOWELS for ch in b):
            return False
        return not (b and b[-1] in _VOWELS)

    def _romaji_to_syms(self, r: str) -> list[str] | None:
        r = r.lower()
        if r in ("n", "nn"):
            s = self.resolve("N")
            return [s] if s else None
        if r in ("xtu", "ltu", "cl", "q"):
            s = self.resolve("cl")
            return [s] if s else None
        if not r or r[-1] not in _VOWELS:
            return None
        c, v = r[:-1], r[-1]
        out = []
        if c:
            s = self.resolve(c)
            if s:
                out.append(s)
            elif len(c) == 2:                      # «ky» → k + y se o modelo não tiver o símbolo
                a, b = self.resolve(c[0]), self.resolve(c[1])
                if not (a and b):
                    return None
                out += [a, b]
            else:
                return None
        sv = self.resolve(v)
        return out + [sv] if sv else None

    def _fix_syms(self, syms) -> list[str] | None:
        """Valida os símbolos vindos do dicionário contra o phonemes.txt do modelo.

        Um dicionário pode citar símbolos que o modelo não tem (ex.: «ty» em «tyu»); nesse caso
        tenta-se separar o grupo em letras que existam («t» + «y»). None = não dá para usar."""
        out = []
        for sym in syms:
            r = self.resolve(sym)
            if r:
                out.append(r)
                continue
            parts = [self.resolve(ch) for ch in sym] if len(sym) > 1 else [None]
            if all(parts):
                out += parts
            else:
                return None
        return out or None

    def phonemize(self, lyric: str):
        """Letra → lista de símbolos do modelo. «HOLD» = prolonga a vogal anterior; «REST» = silêncio;
        None = letra desconhecida."""
        g = lyric.strip()
        if g in ("ー", "-", "—") or g == "":
            return "HOLD"
        if g.lower() in ("r", "sp", "sil", "pau", "rest", "息"):
            return "REST"
        if g == "っ":
            s = self.resolve("cl")
            return [s] if s else None
        for key in (g, g.lower()):
            if key in self.dict:
                fixed = self._fix_syms(self.dict[key])
                if fixed:
                    return fixed
        for c in candidates(g):
            if c in self.dict:
                fixed = self._fix_syms(self.dict[c])
                if fixed:
                    return fixed
        for c in candidates(g):
            syms = self._romaji_to_syms(c)
            if syms:
                return syms
        toks = g.split()      # fonemas do próprio modelo, escritos à mão: «HH AH L OW»
        syms = [self.resolve(t) for t in toks]
        if toks and all(syms):
            return syms
        return None


# ---------------------------------------------------------------- linha de tempo
def _lead_budget(nl: int) -> float:
    """Duração-base (s) das nl consoantes de entrada: a 1.ª pesa por inteiro, as seguintes (y, w, r de «ky», «sha»…)
    pesam meio, porque se articulam em conjunto e uma soma simples dava consoantes enormes."""
    return CONS_DUR * (1.0 + 0.5 * max(nl - 1, 0)) if nl else 0.0


def _cons_scale(opts) -> float:
    """Escala (0.25–2) das consoantes de entrada, pedida em ds_cons_scale (%)."""
    try:
        return min(max(float(opts.get("ds_cons_scale", 100) or 100) / 100.0, 0.25), 2.0)
    except (TypeError, ValueError):
        return 1.0


def _build_items(bank: DiffSingerBank, notes, spb: float, min_vowel: float = 0.0, cons_scale: float = 1.0):
    """Uma entrada por sílaba: início da nota, fim, consoantes de entrada e corpo (vogal…)."""
    items, segs, missing = [], [], set()
    for n in notes:
        s, e = n.start * spb, n.end * spb
        r = None
        ph = (getattr(n, "phonemes", "") or "").strip()
        if ph:   # fonemas escritos à mão têm prioridade
            syms = [bank.resolve(t) for t in ph.split()]
            r = syms if syms and all(syms) else None
            if r is None:
                missing.add(n.lyric)
                continue
        else:
            r = bank.phonemize(n.lyric)
        if r == "HOLD":
            if items:
                items[-1]["e"] = e
                items[-1]["notes"].append((s, e, n.pitch))
                segs.append((s, n.pitch))
            continue
        if r == "REST":
            continue
        if r is None:
            missing.add(n.lyric)
            continue
        k = 0
        while k < len(r) - 1 and bank.is_cons(r[k]):
            k += 1
        lead, body = r[:k], r[k:]
        items.append({"s": s, "e": e, "lead": lead, "body": body, "pitch": n.pitch, "notes": [(s, e, n.pitch)],
                      "cons": min(max(float(getattr(n, "cons", 1.0) or 1.0), 0.25), 4.0)})
    # início de cada sílaba = início das consoantes (limitado pelo fim da vogal anterior)
    for i, it in enumerate(items):
        L = _lead_budget(len(it["lead"])) * it.get("cons", 1.0) * cons_scale
        if i:
            L = min(L, _lead_cap(it["s"] - items[i - 1]["s"], min_vowel))
        it["cs"] = it["s"] - L
        segs.append((it["cs"], it["pitch"]))
    return items, sorted(segs), missing


def _phrases(items):
    out, cur = [], []
    for it in items:
        if cur:
            gap = it["cs"] - cur[-1]["e"]
            span = cur[-1]["e"] - cur[0]["cs"]
            # pausa longa, ou frase já comprida e uma pausa curta (ou, no limite, um corte à força)
            if gap > PHRASE_GAP or (span >= MAX_PHRASE and gap > 0.08) or span >= 1.6 * MAX_PHRASE:
                out.append(cur)
                cur = []
        cur.append(it)
    if cur:
        out.append(cur)
    return out


def _split_body(bank, body, span, durs=None):
    """Reparte a duração do corpo da sílaba (vogal e o que vier a seguir): as consoantes ficam curtas e as vogais
    ficam com o resto. Assim «cat» não dá metade da nota ao «t» final. durs = durações previstas (s), se houver."""
    n = len(body)
    d = list(durs) if durs is not None else [span / n] * n
    cons = [bank.is_cons(x) for x in body]
    nc = sum(cons)
    if n == 1 or nc == 0 or nc == n:
        return d
    cap = min(MAX_CONS, 0.3 * span / nc)
    excess = sum(max(d[j] - cap, 0.0) for j in range(n) if cons[j]) if durs is not None else \
        sum(d[j] - cap for j in range(n) if cons[j] and d[j] > cap)
    for j in range(n):
        if cons[j]:
            d[j] = min(d[j], cap)
    vow = [j for j in range(n) if not cons[j]]
    for j in vow:
        d[j] += excess / len(vow)
    return d


def _bounds(bank, ph):
    """Fronteiras dos fonemas da frase: [(símbolo, tempo, palavra, sílaba)] + início (t0) e fim da frase.

    Cada sílaba é uma «palavra» (como no treino dos modelos de variância); os SP também. A sílaba é -1 nos SP."""
    sp = bank.resolve("SP")
    if sp is None:
        raise RuntimeError(tr("O modelo não tem o símbolo de silêncio SP."))
    t0 = ph[0]["cs"] - HEAD
    bounds = [(sp, t0, 0, -1)]
    w = 0
    for i, it in enumerate(ph):
        if i:
            prev_end = min(ph[i - 1]["e"], it["cs"])
            if it["cs"] - prev_end > 0.02:
                w += 1
                bounds.append((sp, prev_end, w, -1))
        w += 1
        nl, ld, t = len(it["lead"]), it.get("lead_d"), it["cs"]
        for j, sym in enumerate(it["lead"]):
            bounds.append((sym, t, w, i))
            t += ld[j] if ld else (it["s"] - it["cs"]) / nl
        end = min(it["e"], ph[i + 1]["cs"]) if i + 1 < len(ph) else it["e"]
        bd, t = it.get("body_d") or _split_body(bank, it["body"], max(end - it["s"], 0.01)), it["s"]
        for j, sym in enumerate(it["body"]):
            bounds.append((sym, t, w, i))
            t += bd[j]
    last_e = ph[-1]["e"]
    bounds.append((sp, last_e, w + 1, -1))
    return t0, bounds, last_e + TAIL


def _frames(bounds, t0, t_end, ft):
    """Índice (em frames) onde começa cada fonema, mais o fim da frase; cada fonema tem pelo menos 1 frame."""
    times = [b[1] for b in bounds] + [t_end]
    idx = [int(round((t - t0) / ft)) for t in times]
    for i in range(1, len(idx)):
        idx[i] = max(idx[i], idx[i - 1] + 1)
    return idx


def _max_cons(opts) -> float:
    """Duração máxima (s) de cada consoante de entrada prevista pelo modelo de duração (ds_max_cons, em ms)."""
    try:
        v = float(opts.get("ds_max_cons", 0) or 0) / 1000.0
    except (TypeError, ValueError):
        v = 0.0
    return v if v > 0 else MAX_CONS


def _min_vowel(opts) -> float:
    """Vogal mínima (s) pedida nas opções (ds_min_vowel, em ms; 0 = desligado)."""
    try:
        return max(float(opts.get("ds_min_vowel", 0) or 0), 0.0) / 1000.0
    except (TypeError, ValueError):
        return 0.0


def _var_on(opts, key: str) -> bool:
    """Modelo de variância ligado? Interruptor geral («ds_variance») e o de cada modelo."""
    return bool(opts.get("ds_variance", True)) and bool(opts.get(key, True))


def _retime(bank, ph, bounds, idx, ft, opts, lang) -> bool:
    """Modelo de duração: refaz as durações dos fonemas dentro de cada sílaba.

    A vogal continua a começar no início da nota; o que o modelo decide é quanto duram as consoantes de entrada
    (que passam a começar mais cedo ou mais tarde) e como se reparte o corpo da sílaba (vogal, N…).
    Devolve False se não houve modelo/previsão (fica a temporização por omissão)."""
    syms = [b[0] for b in bounds]
    words = np.array([b[2] for b in bounds], dtype=np.int64)
    nw = int(words[-1]) + 1
    word_div = np.bincount(words, minlength=nw)
    frames = np.diff(idx)
    word_dur = np.bincount(words, weights=frames, minlength=nw).astype(np.int64)
    pm, last = [b[3] for b in bounds], None
    pm = [ph[i]["pitch"] if i >= 0 else None for i in pm]
    last = next((x for x in pm if x is not None), 60)
    for k, x in enumerate(pm):               # os SP herdam a nota da sílaba anterior (o primeiro, a seguinte)
        if x is None:
            pm[k] = last
        else:
            last = x
    pred = bank.var.predict_durations(syms, word_div.tolist(), word_dur.tolist(),
                                      [int(round(x)) for x in pm], lang, opts)
    if pred is None:
        return False
    by_item: dict[int, list[int]] = {}
    for k, b in enumerate(bounds):
        if b[3] >= 0:
            by_item.setdefault(b[3], []).append(k)
    ratios = {}
    for i, it in enumerate(ph):
        ks = by_item.get(i)
        if not ks:
            continue
        raw = np.maximum(pred[ks], 0.0) * ft                # segundos, como o modelo previu
        if raw.sum() <= 0:
            continue
        total = float(word_dur[bounds[ks[0]][2]]) * ft      # duração da sílaba (soma final)
        iscons = np.array([bank.is_cons(syms[k]) for k in ks])
        room = total - float(raw[iscons].sum())
        if total > raw.sum() and (~iscons).any() and raw[~iscons].sum() > 0 and room > 0.3 * total:
            # nota mais longa do que o modelo previu: só as vogais esticam; as consoantes ficam com a duração
            # prevista (antes todas esticavam em proporção e as consoantes de notas longas ficavam enormes)
            d = raw.copy()
            d[~iscons] = raw[~iscons] * room / float(raw[~iscons].sum())
        else:
            d = raw * (total / float(raw.sum()))
        nl = len(it["lead"])
        d[:nl] = np.minimum(d[:nl] * _cons_scale(opts), _max_cons(opts))   # o modelo não pode alongar uma consoante para além do razoável
        lead = float(d[:nl].sum())
        if nl > 1 and lead > 1.5 * _max_cons(opts):    # grupos («ky», «sh»+«y»…): no máximo 1,5 consoantes
            d[:nl] *= 1.5 * _max_cons(opts) / lead
            lead = float(d[:nl].sum())
        cap = MAX_LEAD if not i else min(MAX_LEAD, _lead_cap(it["s"] - ph[i - 1]["s"], _min_vowel(opts)))
        if lead > cap > 0:
            d[:nl] *= cap / lead
            lead = cap
        elif cap <= 0:
            d[:nl] = 0.0
            lead = 0.0
        it["cs"] = it["s"] - lead
        it["lead_d"] = [float(x) for x in d[:nl]]
        body = d[nl:]
        ratios[i] = body / body.sum() if body.sum() > 0 else None
    for i, it in enumerate(ph):
        r = ratios.get(i)
        if r is not None:
            end = min(it["e"], ph[i + 1]["cs"]) if i + 1 < len(ph) else it["e"]
            span = max(end - it["s"], 0.01)
            it["body_d"] = [float(x) for x in _split_body(bank, it["body"], span, [span * x for x in r])]
    return True


def _phrase_plan(bank, ph, ft, opts=None, lang=None):
    """Fronteiras (símbolo, tempo) → tokens e durações em frames. Devolve também t0 (início da frase)."""
    t0, bounds, t_end = _bounds(bank, ph)
    idx = _frames(bounds, t0, t_end, ft)
    if opts is not None and _var_on(opts, "ds_var_dur") and bank.var.has("dur"):
        if _retime(bank, ph, bounds, idx, ft, opts, lang or bank.lang):
            t0, bounds, t_end = _bounds(bank, ph)
            idx = _frames(bounds, t0, t_end, ft)
    try:
        toks = [bank.ids[b[0]] for b in bounds]
    except KeyError as ex:
        raise RuntimeError(tr("O modelo não tem o fonema «{p}» (verifique o dicionário e o phonemes.txt).",
                              p=str(ex.args[0])))
    durs = [idx[i + 1] - idx[i] for i in range(len(bounds))]
    return t0, toks, durs, idx[-1], bounds, idx


def _pitch_predictor(bank, ph, bounds, durs, t0, T, ft, opts, lang):
    """Função base_semitons → curva prevista pelo modelo de pitch (ou None se não houver modelo/opção)."""
    if not (_var_on(opts, "ds_var_pitch") and bank.var.has("pitch")):
        return None
    syms = [b[0] for b in bounds]
    word_div = np.bincount([b[2] for b in bounds]).tolist()
    notes, cur = [], 0                       # (MIDI, pausa?, frames): as pausas entre notas viram notas de pausa
    for s, e, m in sorted(n for it in ph for n in it["notes"]):
        a = min(max(int(round((s - t0) / ft)), cur), T)
        if a >= T:
            break
        b = min(max(int(round((e - t0) / ft)), a + 1), T)
        if a > cur:
            notes.append((-1.0, True, a - cur))
        notes.append((float(m), False, b - a))
        cur = b
    if cur < T:
        notes.append((-1.0, True, T - cur))
    if not notes:
        return None
    nm, nr, nd = [n[0] for n in notes], [n[1] for n in notes], [n[2] for n in notes]
    return lambda base: bank.var.predict_pitch(syms, word_div, durs, nm, nr, nd, base, lang, opts)


def _predict_params(bank, bounds, durs, f0, opts, lang):
    """Energia/respiração/voicing/tensão previstos pelo modelo de variância (ou None)."""
    if not (_var_on(opts, "ds_var_params") and bank.var.has("var")):
        return None
    syms = [b[0] for b in bounds]
    word_div = np.bincount([b[2] for b in bounds]).tolist()
    midi = (69.0 + 12.0 * np.log2(np.maximum(f0, 1.0) / 440.0)).astype(np.float32)
    return bank.var.predict_params(syms, word_div, durs, midi, lang, opts)


def _f0_curve(ph, segs, t0, T, ft, spb, opts, pitch, predict=None):
    tf = t0 + (np.arange(T) + 0.5) * ft
    starts = np.array([s for s, _ in segs])
    midis = np.array([m for _, m in segs], dtype=np.float64)
    semi = midis[np.clip(np.searchsorted(starts, tf, side="right") - 1, 0, len(midis) - 1)]
    wd = int(round(float(opts.get("portamento_ms", 60)) / (ft * 1000)))
    if wd > 1:
        k = max(wd // 2, 1)
        for _ in range(2):
            semi = np.convolve(np.pad(semi, (k // 2, k - 1 - k // 2), mode="edge"), np.ones(k) / k, mode="valid")
    if predict is not None:
        out = predict(semi)
        if out is not None and len(out) == T:
            semi = np.asarray(out, dtype=np.float64)
    depth = float(opts.get("vibrato_depth", 0)) / 100.0
    if depth > 0:
        delay, rate = float(opts.get("vibrato_delay_ms", 250)) / 1000.0, float(opts.get("vibrato_rate", 5.5))
        for it in ph:
            a, b = max(int((it["s"] - t0) / ft), 0), min(int((it["e"] - t0) / ft), T)
            if b > a:
                tt = (np.arange(a, b) - a) * ft
                amp = np.clip((tt - delay) / 0.25, 0.0, 1.0)
                semi[a:b] += depth * amp * np.sin(2 * np.pi * rate * np.maximum(tt - delay, 0))
    if pitch:
        semi = semi + pc.sample(pitch, tf / spb) / 100.0
    return np.clip(midi_to_hz(semi), 30.0, 1600.0).astype(np.float32)


def _acoustic_feed(bank, sess, toks, durs, f0, opts, lang=None, params=None):
    T, N = len(f0), len(toks)
    feed, spk = {}, None
    for inp in sess.get_inputs():
        nm, dt = inp.name, _np_dtype(inp.type)
        if nm == "tokens":
            feed[nm] = np.array([toks], dtype=dt)
        elif nm == "durations":
            feed[nm] = np.array([durs], dtype=dt)
        elif nm == "f0":
            feed[nm] = f0[None, :].astype(dt)
        elif nm == "languages":
            feed[nm] = np.full((1, N), bank.languages.get(lang or bank.lang, 0), dtype=dt)
        elif nm == "speedup":
            feed[nm] = np.array(int(opts.get("ds_speedup", 10)), dtype=dt)
        elif nm == "steps":
            feed[nm] = np.array(int(opts.get("ds_steps", 20)), dtype=dt)
        elif nm == "depth":
            feed[nm] = np.array(1.0, dtype=dt)
        elif nm in ("velocity", "speed"):
            feed[nm] = np.ones((1, T), dtype=dt)
        elif nm in ("gender", "energy", "breathiness", "voicing", "tension", "key_shift"):
            pv = (params or {}).get(nm)         # previstos pelo modelo de variância, se existir
            if pv is not None and len(pv) == T:
                feed[nm] = pv[None, :].astype(dt)
            elif nm == "gender" and abs(float(opts.get("ds_gender", 0.0) or 0.0)) > 1e-6:
                # género da faixa (Track.gender): timbre grave (−) ou agudo (+), em −1..1
                g = float(opts["ds_gender"])
                feed[nm] = np.full((1, T), int(round(g)) if np.dtype(dt).kind in "iu" else g, dtype=dt)
            else:
                feed[nm] = np.zeros((1, T), dtype=dt)
        elif nm == "spk_embed":
            vec = bank.speaker_vector(opts.get("ds_speaker", ""))
            if vec is None:
                raise RuntimeError(tr("O modelo é multi-speaker mas não encontrei os ficheiros .emb "
                                      "(lista «speakers» do dsconfig.yaml)."))
            hidden = inp.shape[-1]
            if isinstance(hidden, int) and hidden != len(vec):
                raise RuntimeError(tr("O embedding do speaker tem {a} valores, o modelo espera {b}.",
                                      a=len(vec), b=hidden))
            feed[nm] = np.broadcast_to(vec, (1, T, len(vec))).astype(dt).copy()
        else:
            raise RuntimeError(tr("Entrada desconhecida no modelo acústico: «{n}». Entradas: {all}",
                                  n=nm, all=", ".join(i.name for i in sess.get_inputs())))
    return feed


LN10 = 2.302585092994046


def mel_base_of(bank, mel, opts) -> str:
    """Base do logaritmo do mel que o modelo acústico gera: «e» ou «10».

    Ordem: opção ds_mel_base do projeto > «mel_base» do dsconfig > deteção pelo mínimo do mel
    (com log10 o piso é ≈ -5; com ln é ≈ -11.5)."""
    for v in (str((opts or {}).get("ds_mel_base") or ""), str(bank.cfg.get("mel_base") or "")):
        v = v.strip().lower()
        if v in ("e", "10"):
            return v
    return "10" if float(mel.min()) > -6.5 else "e"


def adapt_mel(bank, mel, opts):
    """Modelos treinados com mel em log10 + vocoder novo (log natural): converte o mel (ln = log10 · ln 10).

    Sem isto o vocoder interpreta o mel com a escala errada: o piso de ruído sobe e a voz sai como ruído."""
    if getattr(bank, "voc_ln", False) and mel_base_of(bank, mel, opts) == "10":
        return (mel * LN10).astype(mel.dtype)
    return mel


def _check_mel_bins(bank, voc, mel):
    """O vocoder tem de receber o nº de bandas mel para que foi feito (ex.: 128). Se não, é erro claro em vez de lixo."""
    for inp in voc.get_inputs():
        if len(inp.shape) == 3 and isinstance(inp.shape[-1], int) and inp.shape[-1] != mel.shape[-1]:
            raise RuntimeError(tr("O modelo acústico gera {a} bandas mel, mas o vocoder «{v}» espera {b}. "
                                  "Use o vocoder com que o voicebank foi treinado (dsconfig: «{n}»).",
                                  a=mel.shape[-1], b=inp.shape[-1], v=os.path.basename(bank.voc_dir or "?"),
                                  n=bank.cfg.get("vocoder") or "nsf_hifigan"))


def _infer(bank, toks, durs, f0, opts, lang=None, params=None) -> np.ndarray:
    ac = bank.acoustic()
    mel = ac.run(None, _acoustic_feed(bank, ac, toks, durs, f0, opts, lang, params))[0]
    voc = bank.vocoder()
    _check_mel_bins(bank, voc, mel)
    mel = adapt_mel(bank, mel, opts)
    feed = {}
    for inp in voc.get_inputs():
        rank = len(inp.shape)
        dt = _np_dtype(inp.type)
        feed[inp.name] = mel.astype(dt) if rank == 3 else f0[None, :].astype(dt)
    wave = np.asarray(voc.run(None, feed)[0], dtype=np.float32).reshape(-1)
    if bank.sr != SR:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(SR, bank.sr)
        wave = resample_poly(wave, SR // g, bank.sr // g).astype(np.float32)
    return wave


def _phrase_key(bank, toks, durs, f0, lang, opts, params=None) -> str:
    h = hashlib.blake2b(digest_size=16)
    h.update(np.asarray(toks, dtype=np.int64).tobytes())
    h.update(np.asarray(durs, dtype=np.int64).tobytes())
    h.update(np.asarray(f0, dtype=np.float32).tobytes())
    for k in sorted(params or {}):
        h.update(k.encode())
        h.update(np.asarray(params[k], dtype=np.float32).tobytes())
    return cache.make_key("ds", bank.signature(), lang, opts.get("ds_steps"), opts.get("ds_speedup"),
                          opts.get("ds_speaker", ""), opts.get("ds_mel_base", ""), opts.get("ds_gender", 0.0),
                          "melfix1", h.hexdigest())


def plan_phrases(bank: DiffSingerBank, notes, tempo: float, opts: dict, pitch=None):
    from core.phonemes import effective
    notes = effective(notes, opts)   # fonemas por nota e dicionário do utilizador (idempotente)
    """Divide a faixa em frases e prepara tudo o que cada uma precisa (fonemas, durações, f0, chave da cache).

    Sem modelos de variância é rápido (sem redes neuronais); com eles, as previsões de duração, pitch e parâmetros
    (dsdur/dspitch/dsvariance) correm aqui e ficam em memória, por isso só as frases alteradas as recalculam.
    Devolve (frases, letras em falta)."""
    spb = 60.0 / tempo
    notes = sorted(notes, key=lambda n: n.start)
    with _plan_lock:
        bank.lang = str(opts.get("ds_lang") or "").strip() or bank.auto_lang
        lang = bank.lang
        ft = bank.hop / bank.sr
        items, segs, missing = _build_items(bank, notes, spb, _min_vowel(opts), _cons_scale(opts))
        phs = _phrases(items)
        pre = [_phrase_plan(bank, ph, ft, opts, lang) for ph in phs]
        if any("lead_d" in it for it in items):      # o modelo de duração mexeu nos inícios das consoantes
            segs = sorted([(h[0], h[2]) for it in items for h in it["notes"][1:]]
                          + [(it["cs"], it["pitch"]) for it in items])
        plans = []
        for ph, (t0, toks, durs, T, bounds, _idx) in zip(phs, pre):
            predict = _pitch_predictor(bank, ph, bounds, durs, t0, T, ft, opts, lang)
            f0 = _f0_curve(ph, segs, t0, T, ft, spb, opts, pitch, predict)
            params = _predict_params(bank, bounds, durs, f0, opts, lang)
            plans.append({"t0": t0, "end": t0 + T * ft, "toks": toks, "durs": durs, "f0": f0, "lang": lang,
                          "params": params, "key": _phrase_key(bank, toks, durs, f0, lang, opts, params)})
    return plans, missing


def _cache_get(path: str):
    if os.path.isfile(path) and os.path.getsize(path) > 100:
        try:
            _, y = wavfile.read(path)
            if y.dtype == np.float32 and y.ndim == 1 and len(y) > 4:
                cache.touch(path)
                return y.copy()
        except Exception:  # noqa: BLE001  ficheiro estragado: calcula de novo
            pass
    return None


def _cache_put(path: str, wave: np.ndarray):
    try:
        cache.ensure_dir()
        part = f"{path[:-4]}.{os.getpid()}.{threading.get_ident()}.part"
        wavfile.write(part, SR, wave.astype(np.float32))
        os.replace(part, path)    # escrita atómica: nunca fica meio ficheiro na cache
    except OSError:
        pass


def phrase_wave(bank: DiffSingerBank, plan: dict, opts: dict, cancel=None):
    """Áudio de uma frase: da cache se já foi calculada, senão corre o DiffSinger e guarda. Devolve (áudio, da_cache)."""
    path = cache.path_for(plan["key"]) if opts.get("use_cache", True) else None
    if path:
        y = _cache_get(path)
        if y is not None:
            return y, True
    with _key_lock(plan["key"]):
        if path:
            y = _cache_get(path)       # outra thread pode ter acabado entretanto
            if y is not None:
                return y, True
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        wave = _infer(bank, plan["toks"], plan["durs"], plan["f0"], opts, plan["lang"], plan.get("params"))
        if path:
            _cache_put(path, wave)
    return wave, False


def pending_phrases(bank: DiffSingerBank, notes, tempo: float, opts: dict, pitch=None) -> tuple[int, int]:
    """(frases ainda por calcular, total de frases): para saber se falta renderizar."""
    plans, _ = plan_phrases(bank, notes, tempo, opts, pitch)
    if not opts.get("use_cache", True):
        return len(plans), len(plans)
    miss = sum(1 for p in plans if not os.path.isfile(cache.path_for(p["key"])))
    return miss, len(plans)


def render_notes(bank: DiffSingerBank, notes, tempo: float, opts: dict, progress=None, pitch=None,
                 cancel=None, from_sec: float = 0.0, skip_earlier: bool = True, collect: bool = True):
    """Sintetiza uma faixa com DiffSinger, frase a frase (cada uma vai para a cache assim que fica pronta).

    from_sec: as frases que acabam antes deste instante são saltadas (skip_earlier) ou deixadas para o fim.
    collect=False só enche a cache (pré-renderização em segundo plano) e devolve None no lugar do áudio.
    Devolve (áudio mono em SR, letras em falta)."""
    plans, missing = plan_phrases(bank, notes, tempo, opts, pitch)
    if not plans:
        return (np.zeros(SR // 2, dtype=np.float32) if collect else None), missing
    ahead = sorted((p for p in plans if p["end"] >= from_sec), key=lambda p: p["t0"])
    behind = sorted((p for p in plans if p["end"] < from_sec), key=lambda p: p["t0"])
    todo = ahead if skip_earlier else ahead + behind
    # Pré-render por partes: limita a janela temporal e o orçamento de frases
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
            time.sleep(0.03)  # cede CPU entre frases pesadas
        if not collect:
            continue
        s = int(round(p["t0"] * SR))
        a = max(0, -s)                         # a frase pode começar antes de 0 (consoante na 1.ª nota)
        w = w[a:]
        n = int(0.005 * SR)
        if len(w) > 2 * n:
            w = w.copy()
            w[:n] *= np.linspace(0, 1, n)
            w[-n:] *= np.linspace(1, 0, n)
        seg = w[:max(len(out) - (s + a), 0)]
        out[s + a:s + a + len(seg)] += seg
    else:
        # ciclo esgotou todo: se ainda há frases fora da janela, pede mais
        if until is not None and not collect and any(p["t0"] > float(until) for p in plans):
            opts["_prerender_more"] = True
    if progress:
        progress(len(todo), len(todo))
    return out, missing
