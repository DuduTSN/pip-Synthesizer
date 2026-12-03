"""Modelos de variância do DiffSinger (formato do OpenUtau), todos opcionais e experimentais.

Um voicebank pode ter, ao lado do modelo acústico, até três pastas com modelos extra:
  dsdur/       duração dos fonemas       (linguistic.onnx + dur.onnx)
  dspitch/     curva de pitch expressiva (linguistic.onnx + pitch.onnx)
  dsvariance/  energia, respiração, voicing, tensão (linguistic.onnx + variance.onnx)
Cada pasta tem o seu dsconfig.yaml. Como no resto do suporte DiffSinger, os nomes das entradas são lidos do
próprio ONNX; se algo falhar (modelo em falta, entrada desconhecida, saída com tamanho errado) o erro fica em
``Variance.notes`` e o programa continua com o comportamento sem variância.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading

import numpy as np

from core import cache
from core.i18n import tr

PARAMS = ("energy", "breathiness", "voicing", "tension")
STAGES = {"dur": ("dsdur", "dur"), "pitch": ("dspitch", "pitch"), "var": ("dsvariance", "variance")}
_MEMO_MAX = 256


def _dtype(onnx_type: str):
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


LOG_PATH = os.path.join(os.path.expanduser("~"), ".pip_synth", "diffsinger.log")


def _log(msg: str):
    """Regista um aviso na consola (se existir: na app sem consola, sys.stderr é None) e em ~/.pip_synth/diffsinger.log."""
    line = f"[DiffSinger/variância] {msg}\n"
    try:
        if sys.stderr:
            sys.stderr.write(line)
    except Exception:  # noqa: BLE001
        pass
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


class Stage:
    """Uma pasta de variância (dsdur, dspitch ou dsvariance) com o seu codificador linguístico e o modelo."""

    def __init__(self, bank, key: str):
        folder, self.mkey = STAGES[key]
        self.bank, self.key = bank, key
        self.dir = os.path.join(bank.root, folder)
        self.cfg: dict = {}
        self.lin_path = self.net_path = None
        self._ids = None
        self._langs = None
        self._speakers = None
        self._lin = self._net = None
        self._lock = threading.RLock()
        cfgp = os.path.join(self.dir, "dsconfig.yaml")
        if os.path.isfile(cfgp):
            from core import diffsinger as ds
            try:
                self.cfg = ds._yaml(cfgp)
            except Exception:  # noqa: BLE001
                self.cfg = {}
            self.lin_path = self.file(str(self.cfg.get("linguistic") or "linguistic.onnx"))
            self.net_path = self.file(str(self.cfg.get(self.mkey) or f"{self.mkey}.onnx"))

    @property
    def available(self) -> bool:
        return bool(self.lin_path and self.net_path)

    def file(self, rel: str) -> str | None:
        if not rel:
            return None
        for base in (self.dir, self.bank.root):
            p = os.path.join(base, rel)
            if os.path.isfile(p):
                return p
        return None

    def signature(self) -> str:
        return "|".join(cache.file_signature(p) if p else "-" for p in (self.lin_path, self.net_path))

    # ------------------------------------------------------------ dados
    def ids(self) -> dict[str, int]:
        if self._ids is None:
            from core import diffsinger as ds
            p = self.file(str(self.cfg.get("phonemes") or "")) or self.file("phonemes.json") or self.file("phonemes.txt")
            self._ids = ds.read_phonemes(p) if p else self.bank.ids
        return self._ids

    def languages(self) -> dict[str, int]:
        if self._langs is None:
            self._langs = self.bank.languages
            p = self.file(str(self.cfg.get("languages") or "")) or self.file("languages.json")
            if p:
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        self._langs = {str(k): int(v) for k, v in json.load(f).items()}
                except (OSError, ValueError):
                    pass
        return self._langs

    def tokens(self, syms, lang: str) -> list[int] | None:
        """Símbolos do modelo acústico → ids deste modelo (que pode ter o seu próprio phonemes). None = falta algum."""
        ids = self.ids()
        out = []
        for s in syms:
            base = s.split("/")[-1]
            for c in (s, base, f"{lang}/{base}"):
                if c in ids:
                    out.append(ids[c])
                    break
            else:
                return None
        return out

    def speaker_vector(self, spec: str):
        """Embedding de speaker deste modelo (ficheiros .emb ao lado do dsconfig dele); senão o do modelo acústico."""
        from core import diffsinger as ds
        if self._speakers is None:
            self._speakers = {}
            for s in self.cfg.get("speakers") or []:
                s = str(s)
                p = self.file(s + ".emb") or self.file(s)
                if p:
                    self._speakers[os.path.basename(s)] = np.fromfile(p, dtype="<f4")
        if self._speakers:
            return ds.mix_speakers(self._speakers, spec)
        return self.bank.speaker_vector(spec)

    # ----------------------------------------------------------- sessões
    def lin(self):
        with self._lock:
            if self._lin is None:
                self._lin = self.bank._session(self.lin_path)
            return self._lin

    def net(self):
        with self._lock:
            if self._net is None:
                self._net = self.bank._session(self.net_path)
            return self._net

    def encode(self, toks, word_div, word_dur, lang: str) -> dict:
        """Codificador linguístico: tokens + palavras → «encoder_out» (e o que mais o modelo devolver)."""
        sess = self.lin()
        n = len(toks)
        feed = {}
        for inp in sess.get_inputs():
            nm, dt = inp.name, _dtype(inp.type)
            if nm == "tokens":
                feed[nm] = np.array([toks], dtype=dt)
            elif nm == "word_div":
                feed[nm] = np.array([list(word_div)], dtype=dt)
            elif nm == "word_dur":
                feed[nm] = np.array([list(word_dur)], dtype=dt)
            elif nm == "languages":
                feed[nm] = np.full((1, n), self.languages().get(lang, 0), dtype=dt)
            else:
                self._unknown(nm, sess)
        names = [o.name for o in sess.get_outputs()]
        return dict(zip(names, sess.run(None, feed)))

    def run(self, enc: dict, extras: dict, length: int, opts: dict) -> dict:
        """Corre o modelo principal. extras: nome → array (ou função(entrada) → array)."""
        sess = self.net()
        feed = {}
        for inp in sess.get_inputs():
            nm, dt = inp.name, _dtype(inp.type)
            if nm in enc:
                feed[nm] = enc[nm]
            elif nm in extras:
                v = extras[nm]
                v = v(inp) if callable(v) else v
                feed[nm] = np.asarray(v).astype(dt)
            elif nm == "steps":
                feed[nm] = np.array(int(opts.get("ds_steps", 20)), dtype=dt)
            elif nm == "speedup":
                feed[nm] = np.array(int(opts.get("ds_speedup", 10)), dtype=dt)
            elif nm == "spk_embed":
                vec = self.speaker_vector(opts.get("ds_speaker", ""))
                if vec is None:
                    raise RuntimeError(tr("O modelo é multi-speaker mas não encontrei os ficheiros .emb "
                                          "(lista «speakers» do dsconfig.yaml)."))
                feed[nm] = np.broadcast_to(vec, (1, length, len(vec))).astype(dt).copy()
            else:
                self._unknown(nm, sess)
        names = [o.name for o in sess.get_outputs()]
        return dict(zip(names, sess.run(None, feed)))

    def _unknown(self, nm, sess):
        raise RuntimeError(tr("Entrada desconhecida no modelo de variância «{s}»: «{n}». Entradas: {all}",
                              s=self.key, n=nm, all=", ".join(i.name for i in sess.get_inputs())))


class Variance:
    """Os três modelos de variância de um voicebank DiffSinger + cache das previsões."""

    def __init__(self, bank):
        self.bank = bank
        self.stages = {k: Stage(bank, k) for k in STAGES}
        self.notes: list[str] = []          # avisos (modelo que falhou, fonema em falta…)
        self._memo: dict[str, object] = {}
        self._mu = threading.Lock()

    def has(self, key: str) -> bool:
        return self.stages[key].available

    def kinds(self) -> list[str]:
        return [k for k in STAGES if self.has(k)]

    def signature(self) -> str:
        return "|".join(self.stages[k].signature() for k in self.kinds()) or "-"

    def note(self, msg: str):
        with self._mu:
            if msg in self.notes:
                return
            self.notes.append(msg)
        _log(msg)

    # --------------------------------------------------------------- cache
    def _key(self, kind: str, opts: dict, *arrays) -> str:
        h = hashlib.blake2b(digest_size=16)
        for a in arrays:
            h.update(np.asarray(a).tobytes())
            h.update(b"|")
        h.update(repr((kind, self.stages[kind].signature(), opts.get("ds_steps"), opts.get("ds_speedup"),
                       opts.get("ds_speaker", ""), opts.get("ds_pitch_expr"))).encode())
        return h.hexdigest()

    def _get(self, key):
        with self._mu:
            return self._memo.get(key)

    def _put(self, key, val):
        with self._mu:
            if len(self._memo) >= _MEMO_MAX:
                self._memo.pop(next(iter(self._memo)))
            self._memo[key] = val

    def _tokens(self, kind: str, syms, lang: str):
        toks = self.stages[kind].tokens(syms, lang)
        if toks is None:
            self.note(tr("O modelo de variância «{s}» não conhece todos os fonemas desta letra.", s=kind))
        return toks

    # ------------------------------------------------------------ duração
    def predict_durations(self, syms, word_div, word_dur, ph_midi, lang: str, opts: dict):
        """Duração prevista (em frames, float) de cada fonema; None se não for possível."""
        st = self.stages["dur"]
        try:
            toks = self._tokens("dur", syms, lang)
            if toks is None:
                return None
            key = self._key("dur", opts, toks, word_div, word_dur, ph_midi)
            hit = self._get(key)
            if hit is not None:
                return hit
            enc = st.encode(toks, word_div, word_dur, lang)
            out = st.run(enc, {"ph_midi": np.array([ph_midi])}, len(toks), opts)
            pred = np.asarray(next(iter(out.values())), dtype=np.float64).reshape(-1)
            if len(pred) != len(toks):
                raise RuntimeError(tr("O modelo de duração devolveu {a} valores, esperava {b}.", a=len(pred), b=len(toks)))
            pred = np.nan_to_num(pred, nan=0.0, posinf=0.0, neginf=0.0)
            self._put(key, pred)
            return pred
        except Exception as ex:  # noqa: BLE001
            self.note(tr("Modelo de duração: {e}", e=str(ex)))
            return None

    # -------------------------------------------------------------- pitch
    def predict_pitch(self, syms, word_div, ph_dur, note_midi, note_rest, note_dur, base, lang: str, opts: dict):
        """Curva de pitch prevista (MIDI, um valor por frame); None se não for possível."""
        st = self.stages["pitch"]
        try:
            toks = self._tokens("pitch", syms, lang)
            if toks is None:
                return None
            base = np.asarray(base, dtype=np.float32)
            T = len(base)
            expr = float(opts.get("ds_pitch_expr", 100)) / 100.0
            key = self._key("pitch", opts, toks, word_div, ph_dur, note_midi, note_rest, note_dur, base)
            hit = self._get(key)
            if hit is not None:
                return hit
            word_dur = _sum_by_words(word_div, ph_dur)
            enc = st.encode(toks, word_div, word_dur, lang)
            extras = {
                "ph_dur": np.array([ph_dur]),
                "note_midi": np.array([note_midi]), "note_rest": np.array([note_rest]),
                "note_dur": np.array([note_dur]),
                "pitch": base[None, :], "expr": np.full((1, T), expr, dtype=np.float32),
                "retake": np.ones((1, T), dtype=bool),
            }
            out = st.run(enc, extras, T, opts)
            pred = np.asarray(out.get("pitch_pred", next(iter(out.values()))), dtype=np.float64).reshape(-1)
            if len(pred) != T:
                raise RuntimeError(tr("O modelo de pitch devolveu {a} frames, esperava {b}.", a=len(pred), b=T))
            pred = np.nan_to_num(pred, nan=0.0)
            if abs(float(pred.mean())) < 12.0 and float(base.mean()) > 30.0:
                pred = pred + base              # o modelo devolveu só o desvio em semitons
            pred = np.clip(pred, base - 12.0, base + 12.0)   # protege contra saídas descontroladas
            self._put(key, pred)
            return pred
        except Exception as ex:  # noqa: BLE001
            self.note(tr("Modelo de pitch: {e}", e=str(ex)))
            return None

    # ---------------------------------------------------------- parâmetros
    def predict_params(self, syms, word_div, ph_dur, pitch_midi, lang: str, opts: dict):
        """{energy|breathiness|voicing|tension: curva por frame}; None se não for possível."""
        st = self.stages["var"]
        try:
            toks = self._tokens("var", syms, lang)
            if toks is None:
                return None
            pitch_midi = np.asarray(pitch_midi, dtype=np.float32)
            T = len(pitch_midi)
            key = self._key("var", opts, toks, word_div, ph_dur, pitch_midi)
            hit = self._get(key)
            if hit is not None:
                return hit
            word_dur = _sum_by_words(word_div, ph_dur)
            enc = st.encode(toks, word_div, word_dur, lang)

            def retake(inp):
                shape = (1, T, inp.shape[-1]) if len(inp.shape) == 3 and isinstance(inp.shape[-1], int) \
                    else (1, T, len(PARAMS)) if len(inp.shape) == 3 else (1, T)
                return np.ones(shape, dtype=bool)

            extras = {"ph_dur": np.array([ph_dur]), "pitch": pitch_midi[None, :], "retake": retake}
            extras.update({p: np.zeros((1, T), dtype=np.float32) for p in PARAMS})
            out = st.run(enc, extras, T, opts)
            res = {}
            for name, arr in out.items():
                base = name[:-5] if name.endswith("_pred") else ""
                if base in PARAMS:
                    a = np.nan_to_num(np.asarray(arr, dtype=np.float32).reshape(-1), nan=0.0)
                    if len(a) == T:
                        res[base] = np.clip(a, -100.0, 100.0)
            if not res:
                raise RuntimeError(tr("O modelo de variância não devolveu nenhum parâmetro reconhecido."))
            self._put(key, res)
            return res
        except Exception as ex:  # noqa: BLE001
            self.note(tr("Modelo de variância: {e}", e=str(ex)))
            return None


def detect(root: str) -> list[str]:
    """Quais modelos de variância existem numa pasta de voicebank (rápido, sem abrir os ONNX)."""
    out = []
    for key, (folder, _m) in STAGES.items():
        d = os.path.join(root, folder)
        if os.path.isfile(os.path.join(d, "dsconfig.yaml")):
            try:
                if sum(1 for f in os.listdir(d) if f.lower().endswith(".onnx")) >= 2:
                    out.append(key)
            except OSError:
                pass
    return out


def _sum_by_words(word_div, ph_dur) -> list[int]:
    """Duração de cada palavra (frames) = soma das durações dos seus fonemas."""
    out, k = [], 0
    for n in word_div:
        out.append(int(sum(int(x) for x in ph_dur[k:k + int(n)])))
        k += int(n)
    return out
