"""Motor de síntese paramétrica HMM (HTS-like):
labels -> durações -> PDFs por estado -> MLPG -> parâmetros (mgc, lf0, bap, vib).

Notas sobre o voicebank de exemplo (ver docs):
  * LF0 é modelado RELATIVO à nota (ln Hz de diferença) – a referência é reconstruída da partitura.
  * VIB é lido mas não aplicado por padrão (semântica dos 2 valores não confirmada).
"""
from __future__ import annotations
import re
from dataclasses import dataclass
import numpy as np

from .htsvoice import HTSVoice, traverse, StreamModel
from .labels import LabelGenerator, Unit, build_units
from .score import Score, VOWELS

NO_VOWEL_UNITS = {"N", "cl"}


# --------------------------------------------------------------------------- MLPG
def mlpg(means: np.ndarray, variances: np.ndarray, windows: list) -> np.ndarray:
    """means/variances: (T, nw*vl) com ordem [janela0 | janela1 | ...]. Devolve (T, vl).
    Resolve (W' P W) c = W' P mu por dimensão (sistema esparso/banda)."""
    from scipy.sparse import diags, vstack
    from scipy.sparse.linalg import spsolve
    T, tot = means.shape
    nw = len(windows)
    vl = tot // nw
    if T == 1:
        return means[:, :vl].copy()
    Ws = []
    for w in windows:
        off = len(w) // 2
        Ws.append(diags([np.full(T - abs(a - off), c) for a, c in enumerate(w)],
                        [a - off for a in range(len(w))], shape=(T, T), format="csr"))
    W = vstack(Ws).tocsc()
    out = np.zeros((T, vl))
    for d in range(vl):
        mu = np.concatenate([means[:, k * vl + d] for k in range(nw)])
        p = 1.0 / np.maximum(np.concatenate([variances[:, k * vl + d] for k in range(nw)]), 1e-10)
        WtP = W.T.multiply(p[None, :]).tocsc()
        out[:, d] = spsolve((WtP @ W).tocsc(), WtP @ mu)
    return out


# --------------------------------------------------------------------------- durações
@dataclass
class PhoneSeg:
    unit: int
    phone: str
    label: str
    frames: int = 0
    state_frames: np.ndarray = None


MAX_CONS_FRAMES = 24   # 120 ms: limite de segurança para consoantes previstas


def _cap(d):
    d = np.maximum(np.round(d), 1).astype(int)
    if d.sum() > MAX_CONS_FRAMES:
        d = np.maximum(np.round(d * MAX_CONS_FRAMES / d.sum()), 1).astype(int)
    return d


def distribute_states(mean: np.ndarray, var: np.ndarray, total: int | None) -> np.ndarray:
    """Regra HTS: sem restrição d=round(mean); com restrição d = mean + rho*var."""
    if total is None:
        d = np.maximum(np.round(mean), 1).astype(int)
        return d
    rho = (total - mean.sum()) / max(var.sum(), 1e-8)
    d = np.round(mean + rho * var)
    d = np.maximum(d, 1).astype(int)
    # ajusta para somar exatamente `total`
    diff = int(total - d.sum())
    i = 0
    while diff != 0 and i < 10000:
        k = i % len(d)
        if diff > 0:
            d[k] += 1; diff -= 1
        elif d[k] > 1:
            d[k] -= 1; diff += 1
        i += 1
    return d


def pitch_reference(units, segs, total_frames, fp):
    ref = np.full(total_frames, np.nan)
    pos = 0
    ranges = []
    for s in segs:
        ranges.append((pos, pos + s.frames))
        pos += s.frames
    # nota por quadro
    note_of = np.full(total_frames, -1)
    for s, (a, b) in zip(segs, ranges):
        p = units[s.unit].pitch
        if p is not None:
            ref[a:b] = np.log(440.0 * 2 ** ((p - 69) / 12.0))
            note_of[a:b] = s.unit
    # preenche lacunas (silêncio) com o vizinho mais próximo (não usado – sem voz)
    idx = np.where(~np.isnan(ref))[0]
    if len(idx) == 0:
        return np.zeros(total_frames)
    ref = np.interp(np.arange(total_frames), idx, ref[idx])
    # suaviza transições entre notas (30 ms; 80 ms em ligaduras)
    out = ref.copy()
    for s, (a, b) in zip(segs, ranges):
        u = units[s.unit]
        if u.kind == "note" and s.phone in VOWELS and a > 0:
            w = int(round((0.08 if u.cont else 0.03) / fp))
            lo, hi = max(a - w // 2, 0), min(a + (w + 1) // 2, total_frames)
            if hi - lo > 1 and abs(ref[lo] - ref[hi - 1]) > 1e-3:
                out[lo:hi] = np.linspace(ref[lo], ref[hi - 1], hi - lo)
    return out



class Synthesizer:
    def __init__(self, voice: HTSVoice):
        self.v = voice
        self.ns = voice.nstate
        self.fp = voice.frame_period / voice.fs      # s por quadro
        self.mods = self._parse_modifications()

    # --- VOICE_MODIFICATION ------------------------------------------------
    def _parse_modifications(self):
        mods = []
        for line in self.v.header_lines:
            m = re.match(r"USE_VOICE_MODIFICATION\[(\w+)\]\[(\d+)-(\d+)\]\[(\d+)\]\[(\d+)\]\[(MEAN|VAR)\]\[(ADD|MUL)\]:(.*)", line)
            if not m:
                continue
            stream, s0, s1, win, dim, what, op, body = m.groups()
            toks = body.split(",")
            pats = []
            for i in range(0, len(toks) - 1, 2):
                rx = re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in toks[i]), re.S)
                pats.append((rx, float(toks[i + 1])))
            mods.append(dict(stream=stream, s0=int(s0), s1=int(s1), win=int(win), dim=int(dim), what=what, op=op, pats=pats))
        return mods

    def _apply_mods(self, stream, state_no, label, mean, var):
        for m in self.mods:
            if m["stream"] != stream or not (m["s0"] <= state_no <= m["s1"]):
                continue
            vl = self.v.streams[stream].vector_length
            k = m["win"] * vl + m["dim"]
            for rx, val in m["pats"]:
                if rx.fullmatch(label):
                    arr = mean if m["what"] == "MEAN" else var
                    arr[k] = arr[k] + val if m["op"] == "ADD" else arr[k] * val
                    break

    # --- planeamento temporal ---------------------------------------------
    def plan(self, units: list, labels: list, spq: float, fixed_timing: bool = True):
        """Devolve lista de PhoneSeg com frames e state_frames."""
        v = self.v
        segs = [PhoneSeg(ui, ph, lb) for (ui, lb), ph in zip(labels, [p for u in units for p in u.phones])]
        # duração prevista (sem restrição) de cada fonema
        pred = []
        for s in segs:
            leaf = traverse(v.duration_tree, v.duration_qs, s.label)
            row = v.duration_pdfs[leaf - 1]
            mean, var = row[: self.ns].astype(float), row[self.ns:].astype(float)
            pred.append((mean, var))
        by_unit = {}
        for k, s in enumerate(segs):
            by_unit.setdefault(s.unit, []).append(k)
        # tempos em quadros
        def fr(q):
            return q * spq / self.fp
        # início da parte vocálica de cada unidade e quadros de consoantes
        cons_frames = {}
        for ui, ks in by_unit.items():
            u = units[ui]
            if u.kind != "note":
                cons_frames[ui] = 0
                continue
            cs = [k for k in ks if segs[k].phone not in VOWELS and segs[k].phone not in NO_VOWEL_UNITS]
            if segs[ks[-1]].phone in VOWELS:
                cons_frames[ui] = int(sum(_cap(pred[k][0]).sum() for k in cs))
            else:
                cons_frames[ui] = 0
        # fronteiras (em quadros, relativas a t0 = início do 1º 'sil')
        t0 = fr(units[0].start_q)
        bounds = []  # (início_vocal, fim_unidade)
        for ui, u in enumerate(units):
            onset = fr(u.start_q) - t0
            bounds.append(onset)
        total_end = fr(units[-1].start_q + units[-1].len_q) - t0
        vowel_start = list(bounds)
        for ui in range(len(units)):
            vowel_start[ui] = bounds[ui]
        # fim da vogal = início das consoantes da próxima unidade
        for ui, ks in by_unit.items():
            u = units[ui]
            nxt_on = bounds[ui + 1] - cons_frames.get(ui + 1, 0) if ui + 1 < len(units) else total_end
            cur_cons_start = bounds[ui] - cons_frames[ui]
            # evita consoantes maiores que o espaço anterior
            seq_total = nxt_on - cur_cons_start
            if seq_total < len(ks) * self.ns:
                seq_total = len(ks) * self.ns
            # distribui: consoantes com duração prevista; vogal (último) preenche
            if u.kind != "note":
                # sil/pau: ocupam todo o intervalo
                tot = int(round(nxt_on - bounds[ui] + cons_frames[ui]))
                segs[ks[0]].frames = max(tot, self.ns)
                continue
            rem = int(round(nxt_on - cur_cons_start))
            for k in ks[:-1]:
                d = _cap(pred[k][0])
                segs[k].state_frames = d
                segs[k].frames = int(d.sum())
                rem -= segs[k].frames
            segs[ks[-1]].frames = max(rem, self.ns)
        # sil/pau: ajusta pelo intervalo (consoantes seguintes foram "emprestadas")
        for ui, ks in by_unit.items():
            u = units[ui]
            if u.kind == "note":
                continue
            nxt_on = bounds[ui + 1] - cons_frames.get(ui + 1, 0) if ui + 1 < len(units) else total_end
            segs[ks[0]].frames = max(int(round(nxt_on - bounds[ui])), self.ns)
        for k, s in enumerate(segs):
            if s.state_frames is None:
                s.state_frames = distribute_states(pred[k][0], pred[k][1], s.frames)
                s.frames = int(s.state_frames.sum())
        return segs

    # --- referência de pitch ----------------------------------------------
    def pitch_reference(self, units, segs, total_frames):
        return pitch_reference(units, segs, total_frames, self.fp)

    # --- geração de parâmetros ----------------------------------------------
    def generate(self, units, labels, spq, use_vib=False) -> dict:
        v = self.v
        segs = self.plan(units, labels, spq)
        T = sum(s.frames for s in segs)
        frame_label, frame_state = [], []
        for s in segs:
            for st, n in enumerate(s.state_frames):
                frame_label += [s.label] * int(n)
                frame_state += [st] * int(n)
        frame_state = np.array(frame_state)
        out = {"frames": T, "segs": segs}
        # cache de folhas por (stream, state, label)
        cache = {}
        for nm in v.stream_names:
            if nm == "VIB" and not use_vib:
                continue
            sm: StreamModel = v.streams[nm]
            nwv = sm.vector_length * sm.nw
            M = np.zeros((T, nwv)); V = np.zeros((T, nwv)); W = np.ones(T)
            for t in range(T):
                key = (nm, frame_state[t], frame_label[t])
                if key not in cache:
                    leaf = traverse(sm.trees[frame_state[t]], sm.questions, frame_label[t])
                    mean = sm.mean(frame_state[t], leaf).astype(float).copy()
                    var = sm.var(frame_state[t], leaf).astype(float).copy()
                    self._apply_mods(nm, frame_state[t] + 2, frame_label[t], mean, var)
                    cache[key] = (mean, var, sm.msd_weight(frame_state[t], leaf))
                M[t], V[t], W[t] = cache[key]
            if sm.is_msd:
                voiced = W > 0.5
                traj = np.zeros((T, sm.vector_length))
                # MLPG por segmento voiced contínuo
                t = 0
                while t < T:
                    if not voiced[t]:
                        t += 1; continue
                    e = t
                    while e < T and voiced[e]:
                        e += 1
                    traj[t:e] = mlpg(M[t:e], V[t:e], sm.windows)
                    t = e
                out[nm.lower()] = traj
                out[nm.lower() + "_voiced"] = voiced
            else:
                out[nm.lower()] = mlpg(M, V, sm.windows)
        out["pitch_ref"] = self.pitch_reference(units, segs, T)
        return out


def params_to_f0(par: dict) -> np.ndarray:
    lf0 = par["lf0"][:, 0] + par["pitch_ref"]
    f0 = np.exp(lf0)
    f0[~par["lf0_voiced"]] = 0.0
    return f0
