"""Treino do zero (modelo HMM/HSMM-like com árvores de decisão) – numpy/scipy puros.

Fluxo:  wav+partitura -> features -> labels full-context -> alinhamento (Viterbi mono, iterativo)
        -> estatísticas por (estado, contexto) -> clustering por árvores (MDL) -> .htsvoice
Streams produzidos: MGC, LF0 (relativo à nota, MSD) e BAP (periodicidade).
"""
from __future__ import annotations
import os
import re
from dataclasses import dataclass, field
import numpy as np

from . import features as F
from .htsvoice import HTSVoice, StreamModel, QuestionSet, Tree, Node, save_htsvoice, pattern_to_regex
from .labels import score_to_labels, tokenize_label
from .score import Score, VOWELS
from .engine import PhoneSeg, pitch_reference

NSTATE = 5
CLASSES = {
    "vogal": "a i u e o", "nasal": "m n N ny my", "oclusiva": "k g t d p b ky gy ty dy py by",
    "fricativa": "s sh z j h hy f", "africada": "ch ts", "glide": "y w", "liquida": "r ry",
    "fechamento": "cl br", "silencio": "sil pau", "surda": "k ky s sh t ty ch ts h hy f p py cl br sil pau",
}


@dataclass
class TrainConfig:
    fs: int = 48000
    frame_period: int = 240
    n_mgc: int = 50
    n_bap: int = 22
    alpha: float = 0.55
    align_iters: int = 6
    align_dims: int = 25             # coeficientes por janela usados no alinhamento
    align_windows: bool = True       # True: estático+Δ+ΔΔ (fronteiras mais nítidas); False: só estático
    mdl: float = 1.0                # fator do critério MDL (maior = árvores menores)
    var_floor_frac: float = 0.01     # piso de variância das folhas (fração da variância global)
    min_occ: dict = field(default_factory=lambda: {"MGC": 30.0, "LF0": 15.0, "BAP": 30.0, "DUR": 3.0})
    max_thresholds: int = 12
    force_fallback_analysis: bool = False
    lead_sec: float = 0.3
    tail_sec: float = 0.4
    comment: str = "TSDEVKIT voice"


# ------------------------------------------------------------------ dataset
def load_score(path: str) -> Score:
    return Score.from_ust(path) if path.lower().endswith(".ust") else Score.from_json(path)


@dataclass
class Utt:
    name: str
    units: list
    labels: list            # [(unit_idx, label)]
    phones: list
    feat: dict
    spq: float
    segs: list = None       # PhoneSeg após alinhamento
    frame_state: np.ndarray = None
    frame_seg: np.ndarray = None


def load_dataset(items, cfg: TrainConfig, log=print):
    utts = []
    for wav, scp in items:
        sc = load_score(scp)
        units, labels = score_to_labels(sc, lead_sec=cfg.lead_sec, tail_sec=cfg.tail_sec)
        ft = F.extract(wav, cfg.fs, cfg.frame_period, cfg.n_mgc, cfg.n_bap, cfg.alpha,
                       force_fallback=cfg.force_fallback_analysis)
        phones = [p for u in units for p in u.phones]
        utts.append(Utt(os.path.basename(wav), units, labels, phones, ft, sc.sec_per_quarter()))
        log(f"  {os.path.basename(wav)}: {len(ft['mgc'])} quadros, {len(phones)} fonemas")
    return utts


# ------------------------------------------------------------------ alinhamento
def _align_obs(u: Utt, cfg: TrainConfig) -> np.ndarray:
    """Observações do alinhamento: estático (+Δ+ΔΔ se cfg.align_windows).

    As derivadas ajudam a localizar fronteiras (o estático sozinho é plano dentro da vogal),
    o que dá consoantes mais nítidas e transições menos borradas.
    """
    D = min(cfg.align_dims, u.feat["mgc"].shape[1])
    static = u.feat["mgc"][:, :D]
    return F.obs_vectors(static) if cfg.align_windows else static


def init_boundaries(u: Utt, cfg: TrainConfig) -> list:
    """Fronteiras iniciais (início,fim) em quadros por fonema, a partir do tempo das notas."""
    fp = cfg.frame_period / cfg.fs
    T = len(u.feat["mgc"])
    f0 = u.feat["f0"]
    vi = np.where(f0 > 0)[0]
    first_voiced = vi[0] if len(vi) else int(0.3 / fp)
    first_note = next(k for k, x in enumerate(u.units) if x.kind == "note")
    cons_fr = int(0.08 / fp)
    offset = first_voiced - u.units[first_note].start_q * u.spq / fp
    onset = [x.start_q * u.spq / fp + offset for x in u.units]
    ncons = []
    for x in u.units:
        c = [p for p in x.phones[:-1] if p not in VOWELS] if x.kind == "note" and x.phones[-1] in VOWELS else []
        ncons.append(len(c))
    starts = []
    for k, x in enumerate(u.units):
        cs = onset[k] - (cons_fr if ncons[k] else 0)
        starts.append(cs)
    bounds = []
    for k, x in enumerate(u.units):
        end_unit = starts[k + 1] if k + 1 < len(u.units) else T
        start_unit = 0 if k == 0 else starts[k]
        n = len(x.phones)
        if x.kind != "note":
            bounds.append((start_unit, end_unit)); continue
        cur = start_unit
        for i, p in enumerate(x.phones):
            if i < ncons[k]:
                e = cur + cons_fr / ncons[k]
            else:
                e = end_unit
            bounds.append((cur, e)); cur = e
    # monotonia e duração mínima
    out, cur = [], 0
    minf = NSTATE
    for i, (s, e) in enumerate(bounds):
        s = max(int(round(s)), cur)
        e = max(int(round(e)), s + minf)
        out.append([s, e]); cur = e
    # ajusta ao total T (comprime se passou)
    if out[-1][1] > T:
        sc = T / out[-1][1]
        cur = 0
        for i, (s, e) in enumerate(out):
            ns = cur; ne = max(int(round(e * sc)), ns + minf); out[i] = [ns, ne]; cur = ne
    out[-1][1] = T
    return out


def _uniform_states(s, e):
    n = e - s
    cuts = np.linspace(s, e, NSTATE + 1).round().astype(int)
    return cuts


def _gauss_ll(X, mu, var):
    """X (T,D); mu,var (S,D) -> (T,S) log-verossimilhança diag."""
    prec = 1.0 / var
    ll = -0.5 * (X ** 2 @ prec.T - 2 * X @ (mu * prec).T + (mu ** 2 * prec).sum(1) + np.log(var).sum(1) + X.shape[1] * np.log(2 * np.pi))
    return ll


def viterbi_lr(ll: np.ndarray) -> np.ndarray:
    """Esquerda-direita sem saltos. ll (T,S) -> estado por quadro (T,)."""
    T, S = ll.shape
    if T < S:
        raise ValueError("áudio mais curto que nº de estados")
    delta = np.full(S, -np.inf); delta[0] = ll[0, 0]
    back = np.zeros((T, S), dtype=bool)
    for t in range(1, T):
        adv = np.concatenate([[-np.inf], delta[:-1]])
        ch = adv > delta
        back[t] = ch
        delta = np.where(ch, adv, delta) + ll[t]
    path = np.empty(T, dtype=int)
    g = S - 1
    for t in range(T - 1, -1, -1):
        path[t] = g
        if back[t, g]:
            g -= 1
    return path


def finish_segs(u: Utt):
    """A partir de u._state_cuts / u._bounds cria segs, frame_state, frame_seg."""
    T = len(u.feat["mgc"])
    segs, fs_, fseg = [], np.zeros(T, int), np.zeros(T, int)
    for k, ((ui, lb), ph) in enumerate(zip(u.labels, u.phones)):
        cuts = u._state_cuts[k]
        sf = np.diff(cuts)
        segs.append(PhoneSeg(ui, ph, lb, int(sf.sum()), sf))
        for st in range(NSTATE):
            fs_[cuts[st]:cuts[st + 1]] = st
        fseg[cuts[0]:cuts[-1]] = k
    u.segs, u.frame_state, u.frame_seg = segs, fs_, fseg


def path_to_cuts(u: Utt, path):
    new_cuts, new_b = [], []
    for k in range(len(u.phones)):
        fr = np.where((path >= k * NSTATE) & (path < (k + 1) * NSTATE))[0]
        cuts = [fr[0]]
        for st in range(NSTATE):
            f2 = np.where(path == k * NSTATE + st)[0]
            cuts.append(f2[-1] + 1 if len(f2) else cuts[-1])
        new_cuts.append(cuts); new_b.append((fr[0], fr[-1] + 1))
    u._bounds, u._state_cuts = new_b, new_cuts


def align_all(utts, cfg: TrainConfig, log=print):
    # observações do alinhamento (estático [+Δ+ΔΔ])
    O = [_align_obs(u, cfg) for u in utts]
    D = O[0].shape[1]
    # 1) segmentação inicial uniforme por nota
    for u in utts:
        b = init_boundaries(u, cfg)
        u._bounds = b
    phone_set = sorted({p for u in utts for p in u.phones})
    pid = {p: i for i, p in enumerate(phone_set)}
    gl_mu = np.concatenate(O).mean(0)
    gl_var = np.concatenate(O).var(0) + 1e-3
    mu = np.tile(gl_mu, (len(phone_set), NSTATE, 1)); var = np.tile(gl_var, (len(phone_set), NSTATE, 1))
    for it in range(cfg.align_iters):
        # estimativa de gaussianas a partir das fronteiras / caminhos atuais
        S1 = np.zeros((len(phone_set), NSTATE, D)); S2 = np.zeros_like(S1); N = np.zeros((len(phone_set), NSTATE))
        for ui, u in enumerate(utts):
            X = O[ui]
            for k, (s, e) in enumerate(u._bounds):
                cuts = u._state_cuts[k] if it > 0 else _uniform_states(s, e)
                for st in range(NSTATE):
                    seg = X[cuts[st]:cuts[st + 1]]
                    if len(seg):
                        p = pid[u.phones[k]]
                        S1[p, st] += seg.sum(0); S2[p, st] += (seg ** 2).sum(0); N[p, st] += len(seg)
        m = N > 3
        mu_n = np.where(m[..., None], S1 / np.maximum(N, 1)[..., None], gl_mu)
        var_n = np.where(m[..., None], S2 / np.maximum(N, 1)[..., None] - mu_n ** 2, gl_var)
        mu, var = mu_n, np.maximum(var_n, 0.05 * gl_var + 1e-4)
        # realinhamento
        tot = 0.0
        for ui, u in enumerate(utts):
            X = O[ui]
            S = len(u.phones) * NSTATE
            idx_p = np.repeat([pid[p] for p in u.phones], NSTATE)
            idx_s = np.tile(np.arange(NSTATE), len(u.phones))
            ll_t = _gauss_ll(X, mu.reshape(-1, D), var.reshape(-1, D))     # (T, P*5)
            cols = idx_p * NSTATE + idx_s
            ll = ll_t[:, cols]
            path = viterbi_lr(ll)
            tot += ll[np.arange(len(path)), path].mean()
            path_to_cuts(u, path)
        log(f"  alinhamento iter {it + 1}/{cfg.align_iters}: ll média/quadro {tot / len(utts):.2f}")
    for u in utts:
        finish_segs(u)
    return utts


# ------------------------------------------------------------------ estatísticas
class Stats:
    def __init__(self, n_ctx, D):
        self.occ = np.zeros((NSTATE, n_ctx)); self.s1 = np.zeros((NSTATE, n_ctx, D)); self.s2 = np.zeros((NSTATE, n_ctx, D))
        self.occ_all = np.zeros((NSTATE, n_ctx))      # para MSD (voiced+unvoiced)


def utt_observations(u: Utt, cfg: TrainConfig):
    T = len(u.feat["mgc"])
    ref = pitch_reference(u.units, u.segs, T, cfg.frame_period / cfg.fs)
    voiced = u.feat["f0"] > 0
    lf0 = np.where(voiced, u.feat["lf0"] - ref, 0.0)
    return {"MGC": F.obs_vectors(u.feat["mgc"]), "BAP": F.obs_vectors(u.feat["bap"]),
            "LF0": F.obs_vectors_msd(lf0[:, None], voiced)}, voiced


def collect(utts, cfg: TrainConfig):
    ctx_id, ctx_list = {}, []
    for u in utts:
        for _, lb in u.labels:
            if lb not in ctx_id:
                ctx_id[lb] = len(ctx_list); ctx_list.append(lb)
    N = len(ctx_list)
    D_m, D_b = cfg.n_mgc * 3, cfg.n_bap * 3
    st = {"MGC": Stats(N, D_m), "LF0": Stats(N, 3), "BAP": Stats(N, D_b)}
    dur = Stats(N, NSTATE)
    for u in utts:
        T = len(u.feat["mgc"])
        # frames fora de qualquer fonema (antes do 1º / depois do último) ficam de fora
        lab_of_seg = np.array([ctx_id[lb] for _, lb in u.labels])
        cid = lab_of_seg[u.frame_seg]
        sidx = u.frame_state
        O, voiced = utt_observations(u, cfg)
        for name, S in st.items():
            ob = O[name]
            for s in range(NSTATE):
                m = sidx == s
                ids = cid[m]
                if name == "LF0":
                    np.add.at(S.occ_all[s], ids, 1.0)
                    mv = voiced[m]
                    ids, ob_s = ids[mv], ob[m][mv]
                else:
                    ob_s = ob[m]
                np.add.at(S.occ[s], ids, 1.0)
                np.add.at(S.s1[s], ids, ob_s)
                np.add.at(S.s2[s], ids, ob_s ** 2)
        for k, sg in enumerate(u.segs):
            c = lab_of_seg[k]
            d = sg.state_frames.astype(float)
            dur.occ[0, c] += 1; dur.s1[0, c] += d; dur.s2[0, c] += d ** 2
    return ctx_list, st, dur


# ------------------------------------------------------------------ perguntas
class QuestionBank:
    def __init__(self, ctx_list, cfg: TrainConfig, max_thr=12):
        self.ctx = ctx_list
        toks = [tokenize_label(l) for l in ctx_list]
        self.lits = [t[0] for t in toks[0]]
        nf = len(self.lits)
        self.vals = [[t[i][1] for t in toks] for i in range(nf)]
        self.names, self.patterns, self.fn = [], [], []   # fn: np.bool_ (N,)
        N = len(ctx_list)
        arr = [np.array(v, dtype=object) for v in self.vals]
        num = lambda s: -int(s[1:]) if s.startswith("m") and s[1:].isdigit() else int(s) if s.lstrip("-").isdigit() else None

        def pat(i, v):
            close = self.lits[i + 1] if i + 1 < nf else ""
            return f"*{self.lits[i]}{v}{close}" + ("*" if close or True else "")

        def add(name, i, values):
            m = np.isin(arr[i], list(values))
            if m.all() or not m.any():
                return
            self.names.append(name)
            close = self.lits[i + 1] if i + 1 < nf else ""
            self.patterns.append([f"*{self.lits[i]}{v}{close}" + ("*" if close else "") for v in sorted(values)])
            self.fn.append(m)

        for i in range(nf):
            vs = sorted(set(self.vals[i]))
            if len(vs) < 2:
                continue
            nums = {v: num(v) for v in vs if v != "xx" and num(v) is not None}
            is_num = len(nums) >= 0.8 * len([v for v in vs if v != "xx"]) and len(nums) > 3
            if i in (1, 2, 3, 4, 5):              # fonemas LL L C R RR
                for v in vs:
                    add(f"F{i:03d}_{v}", i, [v])
                for cn, ph in CLASSES.items():
                    add(f"F{i:03d}_cls_{cn}", i, [p for p in ph.split() if p in vs])
            elif is_num:
                if "xx" in vs:
                    add(f"F{i:03d}_xx", i, ["xx"])
                srt = sorted(nums.items(), key=lambda kv: kv[1])
                allnum = [v for v, _ in srt]
                qs = np.unique(np.quantile([nums[v] for v in vs if v in nums], np.linspace(0.05, 0.95, max_thr)))
                for t in qs:
                    add(f"F{i:03d}_le{t:g}", i, [v for v in allnum if nums[v] <= t])
                if len(vs) <= 8:
                    for v in vs:
                        add(f"F{i:03d}_{v}", i, [v])
            elif len(vs) <= 60:
                for v in vs:
                    add(f"F{i:03d}_{v}", i, [v])
        self.M = np.array(self.fn)             # (Q, N)
        self.verify(N)

    def verify(self, N, sample=150):
        rng = np.random.default_rng(0)
        idx = rng.choice(N, min(sample, N), replace=False)
        bad = 0
        for q, pats in enumerate(self.patterns):
            rx = [pattern_to_regex(p) for p in pats]
            for j in idx:
                got = any(r.fullmatch(self.ctx[j]) for r in rx)
                if got != bool(self.M[q, j]):
                    bad += 1
                    self.M[q] = np.array([any(r.fullmatch(l) for r in rx) for l in self.ctx])
                    break
        self.n_recomputed = bad
        keep = [q for q in range(len(self.names)) if 0 < self.M[q].sum() < N]
        self.names = [self.names[q] for q in keep]; self.patterns = [self.patterns[q] for q in keep]; self.M = self.M[keep]


# ------------------------------------------------------------------ árvores
def _loglik(occ, s1, s2, floor):
    mean = s1 / np.maximum(occ, 1e-9)[..., None]
    var = np.maximum(s2 / np.maximum(occ, 1e-9)[..., None] - mean ** 2, floor)
    return -0.5 * occ * np.log(var).sum(-1)


def _msd_ll(ov, oa):
    w = np.clip(ov / np.maximum(oa, 1e-9), 1e-6, 1 - 1e-6)
    return ov * np.log(w) + (oa - ov) * np.log(1 - w)


@dataclass
class BuiltTree:
    nodes: dict
    leaves: list          # idx base 1 -> (mean, var, weight)
    leaf_only: str = None
    used_questions: set = field(default_factory=set)
    state: int = 2


def build_tree(qb: QuestionBank, occ, s1, s2, occ_all=None, min_occ=30.0, mdl=1.0, name="x", state=2, var_floor=None):
    N, D = s1.shape
    msd = occ_all is not None
    total = occ_all.sum() if msd else occ.sum()
    penalty = mdl * 0.5 * (2 * D + (1 if msd else 0)) * np.log(max(total, 2.0))
    floor = var_floor if var_floor is not None else np.full(D, 1e-6)
    M = qb.M.astype(np.float32)
    nodes, leaves, counter = {}, [], [0]
    used = set()

    def leaf_stats(I):
        o, a, b = occ[I].sum(), s1[I].sum(0), s2[I].sum(0)
        mean = a / max(o, 1e-9)
        var = np.maximum(b / max(o, 1e-9) - mean ** 2, floor)
        w = (o / max(occ_all[I].sum(), 1e-9)) if msd else 1.0
        return mean, var, w

    def score(o, a, b, oa):
        ll = _loglik(o, a, b, floor)
        return ll + (_msd_ll(o, oa) if msd else 0)

    def make_leaf(I):
        leaves.append(leaf_stats(I))
        return f"{name}_s{state}_{len(leaves)}"

    def grow(I):
        o, a, b = occ[I], s1[I], s2[I]
        oa = occ_all[I] if msd else None
        base = score(o.sum(), a.sum(0), b.sum(0), oa.sum() if msd else None)
        Mi = M[:, I]
        yo = Mi @ o; ya = Mi @ a; yb = Mi @ b
        no_ = o.sum() - yo; na = a.sum(0) - ya; nb = b.sum(0) - yb
        if msd:
            yoa = Mi @ oa; noa = oa.sum() - yoa
        else:
            yoa = noa = None
        gain = score(yo, ya, yb, yoa) + score(no_, na, nb, noa) - base
        mo = yo if not msd else yoa
        mn = no_ if not msd else noa
        gain = np.where((mo >= min_occ) & (mn >= min_occ), gain, -np.inf)
        q = int(np.argmax(gain))
        if not np.isfinite(gain[q]) or gain[q] <= penalty:
            return make_leaf(I)
        sel = qb.M[q, I]
        my = counter[0] = counter[0] + 1
        idx = -my if my else 0
        node_id = idx
        used.add(q)
        yes = grow(I[sel]); no = grow(I[~sel])
        nodes[node_id] = Node(qb.names[q], no, yes)
        return node_id

    I = np.arange(N)[(occ_all if msd else occ) > 0]
    if len(I) == 0:
        raise ValueError("sem dados")
    root = grow(I)
    if isinstance(root, str):
        return BuiltTree({}, leaves, leaf_only=root, used_questions=set(), state=state)
    # renumera: raiz = 0, demais -1,-2,... (convenção HTS)
    remap = {root: 0}
    order = [k for k in sorted(nodes, reverse=True) if k != root]   # -1,-2,...
    for new, old in enumerate(order, start=1):
        remap[old] = -new
    # nota: 'root' foi o último criado (id mais negativo) – remap garante raiz=0
    fix = lambda c: remap[c] if isinstance(c, int) else c
    out = {remap[k]: Node(n.question, fix(n.no), fix(n.yes)) for k, n in nodes.items()}
    return BuiltTree(out, leaves, used_questions=used, state=state)


# ------------------------------------------------------------------ montagem do voicebank
def _header(cfg: TrainConfig, nbap, comment, fmt="HTS_SVSS_DEVKIT"):
    return [
        "[GLOBAL]", "HTS_VOICE_VERSION:1.0", f"SAMPLING_FREQUENCY:{cfg.fs}", f"FRAME_PERIOD:{cfg.frame_period}",
        f"NUM_STATES:{NSTATE}", "NUM_STREAMS:3", "STREAM_TYPE:MGC,LF0,BAP", f"FULLCONTEXT_FORMAT:{fmt}",
        "FULLCONTEXT_VERSION:1.0", f"COMMENT:{comment}", "[STREAM]",
        f"VECTOR_LENGTH[MGC]:{cfg.n_mgc}", "VECTOR_LENGTH[LF0]:1", f"VECTOR_LENGTH[BAP]:{nbap}",
        "IS_MSD[MGC]:0", "IS_MSD[LF0]:1", "IS_MSD[BAP]:0",
        "NUM_WINDOWS[MGC]:3", "NUM_WINDOWS[LF0]:3", "NUM_WINDOWS[BAP]:3",
        "USE_AVAILABLE_RANGE[MGC]:0", "USE_AVAILABLE_RANGE[LF0]:0", "USE_AVAILABLE_RANGE[BAP]:0",
        f"OPTION[MGC]:GAMMA=0,LN_GAIN=1,ALPHA={cfg.alpha}", "OPTION[LF0]:", "OPTION[BAP]:PERIODICITY=1",
    ]


def train_voice(utts, cfg: TrainConfig, log=print) -> HTSVoice:
    log("[1/4] alinhamento")
    align_all(utts, cfg, log)
    log("[2/4] estatísticas")
    ctx, st, dur = collect(utts, cfg)
    log(f"  {len(ctx)} contextos únicos")
    qb = QuestionBank(ctx, cfg, cfg.max_thresholds)
    log(f"  {len(qb.names)} perguntas ({qb.n_recomputed} recalculadas por colisão de padrões)")
    log("[3/4] clustering (árvores de decisão, MDL)")
    streams, qs_all = {}, {}
    allm = {n: (st[n].s1.sum((0, 1)) / max(st[n].occ.sum(), 1), st[n].s2.sum((0, 1)) / max(st[n].occ.sum(), 1)) for n in st}
    for name in ("MGC", "LF0", "BAP"):
        S = st[name]
        D = S.s1.shape[2]
        gm, g2 = allm[name]
        floor = np.maximum(cfg.var_floor_frac * (g2 - gm ** 2), 1e-6)
        trees, pdfs, qnames = [], [], {}
        for s in range(NSTATE):
            bt = build_tree(qb, S.occ[s], S.s1[s], S.s2[s], S.occ_all[s] if name == "LF0" else None,
                            cfg.min_occ[name], cfg.mdl, name.lower(), s + 2, floor)
            rows = []
            for mean, var, w in bt.leaves:
                rows.append(np.concatenate([mean, var] + ([[w]] if name == "LF0" else [])))
            pdfs.append(np.array(rows, dtype=np.float32))
            for q in bt.used_questions:
                qnames[qb.names[q]] = qb.patterns[q]
            trees.append(Tree(s + 2, bt.nodes, bt.leaf_only))
            log(f"  {name} estado {s + 2}: {len(bt.leaves)} folhas")
        vl = cfg.n_mgc if name == "MGC" else 1 if name == "LF0" else cfg.n_bap
        streams[name] = StreamModel(name, vl, name == "LF0", [w.copy() for w in F.WINDOWS], pdfs,
                                    QuestionSet(qnames), trees, False, None, "")
    gmd = dur.s1[0].sum(0) / dur.occ[0].sum()
    var_floor = np.ones(NSTATE)
    bt = build_tree(qb, dur.occ[0], dur.s1[0], dur.s2[0], None, cfg.min_occ["DUR"], cfg.mdl, "dur", 2, var_floor)
    dq = {qb.names[q]: qb.patterns[q] for q in bt.used_questions}
    dpdf = np.array([np.concatenate([m, v]) for m, v, _ in bt.leaves], dtype=np.float32)
    log(f"  DUR: {len(bt.leaves)} folhas")
    log("[4/4] montagem do voicebank")
    v = HTSVoice({"NUM_STATES": str(NSTATE), "SAMPLING_FREQUENCY": str(cfg.fs), "FRAME_PERIOD": str(cfg.frame_period),
                  "STREAM_TYPE": "MGC,LF0,BAP", "COMMENT": cfg.comment},
                 _header(cfg, cfg.n_bap, cfg.comment), ["MGC", "LF0", "BAP"], dpdf, QuestionSet(dq),
                 Tree(2, bt.nodes, bt.leaf_only))
    v.streams = streams
    return v
