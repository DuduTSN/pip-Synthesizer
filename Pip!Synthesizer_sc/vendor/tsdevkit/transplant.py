"""Transplante de uma voz treinada (formato DEVKIT) para as árvores de um voicebank do CeVIO.

Problema que resolve
--------------------
Um modelo treinado com o `train`/`finetune` (ou o «dudu» do HtsToolGui) tem árvores com perguntas
geradas pelo devkit (`F002_a`, `F037_le28.6818`...). O CeVIO avalia as perguntas nos *seus* labels e
escolhe folhas erradas nas transições entre notas; árvores com perguntas enormes (centenas de padrões)
são mesmo recusadas. Trazer essas árvores para dentro de um .tsvoice do CeVIO não funciona.

Solução
-------
Mantém-se TUDO do .tsvoice original (cabeçalho, árvores, perguntas, janelas, VIB, realinhamento) e só se
trocam as médias/variâncias das folhas:
  1. geram-se milhares de labels de partituras aleatórias (o mesmo gerador do devkit);
  2. cada label é levado às duas árvores -> pares (folha do CeVIO, folha da voz treinada);
  3. cada folha do CeVIO recebe a mistura ponderada das folhas da voz treinada que lhe correspondem;
     folhas que nenhum label alcança recebem a média das folhas irmãs preenchidas (sobe na árvore);
  4. o ganho (c0 do MGC, LN_GAIN=1) é recalibrado pela mediana ponderada da diferença entre as duas vozes
     (sem isto o resultado fica ~ -90 dB, ou seja, silêncio);
  5. as durações são limitadas ao intervalo do modelo original.
Por omissão (MGC+BAP) o MGC/BAP da voz treinada é *alinhado no tempo* com as durações do CeVIO (`warp`): cada estado do
CeVIO recebe o que a voz treinada tem no mesmo instante relativo do fonema, e as durações, o LF0, o VIB e o realinhamento
ficam os do CeVIO. Transplantar a duração ('dur') só é seguro se o modelo treinado repartir a variância pelos estados
como o do CeVIO; com o m603 + dudu_teste2 deslocava 48 % de cada vogal para o último estado e o pitch derivava (~2,5x mais).
Limitações: ~80 % das folhas do CeVIO são alcançadas pelo gerador de labels; as restantes usam aproximação.
"""
from __future__ import annotations
import collections
import random
import re
import struct
import numpy as np

from . import htsvoice as H, labels as L, score as S, tsformat

ALL_PARTS = ("mgc", "bap", "dur", "lf0")
DEFAULT_PARTS = ("mgc", "bap")


# ------------------------------------------------------------------ ficheiros
def _as_hts_bytes(data: bytes, path: str) -> bytes:
    return tsformat.tsvoice_to_htsvoice(data) if path.lower().endswith(".tsvoice") else data


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _header_info(hts: bytes):
    base = hts.index(b"[DATA]\n") + len(b"[DATA]\n")
    text = hts[:base].decode("utf-8")
    pos = {}
    sec = None
    for line in text.split("\n"):
        if line.startswith("["):
            sec = line.strip()
        elif sec == "[POSITION]" and ":" in line:
            k, v = line.split(":", 1)
            pos[k.strip()] = [tuple(int(x) for x in r.split("-")) for r in v.split(",") if "-" in r]
    return base, text, pos


# ------------------------------------------------------------------ labels
# Os 5 campos de código do cabeçalho: _{LLok}%{Lopt}^{Copt}_{Ropt}~{RRok}
#   00 = natural | 01..07 = OK | 08..0F = Option1..8 | 10..1F = NG/root
# O devkit gera sempre 00, pelo que as folhas do CeVIO condicionadas a estes
# códigos ( *_Phone_Option1 / *_Phone_NG / *_Phone_OK ) nunca eram alcançadas.
# A sonda passa a variá-los.
_CODE5 = re.compile(r"(_)(\d\d)(%)(\d\d)(\^)(\d\d)(_)(\d\d)(~)(\d\d)(-)")
_FIELDS = (1, 3, 5, 7, 9)                   # grupos (0-based) dos 5 campos


def _code(rnd):
    r = rnd.random()
    if r < 0.60:
        return None                          # mantém 00 (natural)
    if r < 0.75:
        return f"{rnd.randrange(1, 0x08):02X}"        # 01..07  -> OK
    if r < 0.90:
        return f"{rnd.randrange(0x08, 0x10):02X}"     # 08..0F  -> Option1..8
    return f"{rnd.randrange(0x10, 0x20):02X}"         # 10..1F  -> NG/root


def vary_copt(lab: str, rnd) -> str:
    """Introduz, por vezes, códigos de opção/NG nos campos do cabeçalho."""
    def sub(m):
        g = list(m.groups())
        for k in _FIELDS:
            c = _code(rnd)
            if c is not None and g[k] == "00":
                g[k] = c
        return "".join(g)
    return _CODE5.sub(sub, lab, count=1)


# kana com拗音 (きゃ, しょ, てぃ, ふぁ…) – dão os fonemas ky/gy/ny/py/hy/ry/ty/dy/by/my/f/w
YOON = ["きゃ", "きゅ", "きょ", "ぎゃ", "ぎゅ", "ぎょ", "しゃ", "しゅ", "しょ", "じゃ", "じゅ", "じょ",
        "ちゃ", "ちゅ", "ちょ", "にゃ", "にゅ", "にょ", "ひゃ", "ひゅ", "ひょ", "びゃ", "びゅ", "びょ",
        "ぴゃ", "ぴゅ", "ぴょ", "みゃ", "みゅ", "みょ", "りゃ", "りゅ", "りょ",
        "てぃ", "てゅ", "てょ", "でぃ", "でゅ", "でょ", "しぇ", "ちぇ", "じぇ",
        "ふぁ", "ふぃ", "ふぇ", "ふぉ", "うぃ", "うぇ", "いぇ", "つぁ", "つぃ", "つぇ", "つぉ", "ゔぁ"]
PLAIN = [k for k in S.KANA if k not in "をゐゑっ" and len(k) == 1]
TEMPOS = [40, 55, 66, 72, 80, 90, 100, 112, 120, 132, 150, 168, 180, 200, 240]
BEATS = [(4, 4), (3, 4), (2, 4), (6, 8), (5, 8), (12, 8), (2, 2), (4, 8)]
DYNAMICS = ["n", "n", "c", "d", "ff", "f", "mf", "mp", "p", "pp", "ppp"]
# Frações de redonda (inclui trios e colcheias finas).  Combinadas com um
# tempo aleatório em 40..300 batem em todos os limiares de C-Note_Len_Sec<=N
# (1 cs a 1 cs) – com a grelha antiga havia intervalos impossíveis p. ex.
# 123..126 cs, que deixavam folhas do CeVIO permanentemente inalcançáveis.
LENGTHS = [1 / 48, 1 / 32, 1 / 24, 1 / 16, 1 / 12, 1 / 10, 1 / 8, 1 / 6, 1 / 5,
           1 / 4, 1 / 3, 3 / 8, 1 / 2, 2 / 3, 3 / 4, 1, 4 / 3, 3 / 2, 2, 3, 4]


def random_labels(n_scores=3000, seed=7):
    """Labels de sondeio: partituras aleatórias o mais variadas possível.

    Cada recurso que o voicebank do CeVIO pergunta tem de aparecer aqui, senão a
    folha correspondente fica sem dados e recebe a média das folhas irmãs.
    """
    rnd = random.Random(seed)
    labs = []
    for _ in range(n_scores):
        sc = S.Score(rnd.randrange(40, 301), rnd.choice(BEATS), rnd.randrange(12))
        if rnd.random() < 0.25:                     # começa por pausa -> sil+pau
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1]), "R"))
        p = rnd.randrange(36, 96)
        # nº de frases: as perguntas C-Song_Len_Phrase<=N do CeVIO exigem
        # partituras com até ~30 frases (o campo /J:@ é o nº total de frases)
        for _ph in range(rnd.choice([1, 2, 2, 3, 4, 4, 5, 6, 8, 10, 12, 15, 18, 22, 26, 30])):
            for _n in range(rnd.randrange(1, 12)):
                p = max(36, min(95, p + rnd.choice([-19, -12, -7, -5, -2, -1, 0, 0, 1, 2, 3, 5, 7, 12, 19])))
                r = rnd.random()
                if r < 0.05:
                    lyr = "っ"                        # cl
                elif r < 0.10:
                    lyr = "br"                        # respiração
                elif r < 0.16:
                    lyr = "ー"
                elif r < 0.55:
                    lyr = rnd.choice(YOON)
                else:
                    lyr = rnd.choice(PLAIN)
                sc.notes.append(S.Note(p, rnd.choice(LENGTHS), lyr, rnd.choice(DYNAMICS)))
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1, 2]), "R"))
        if rnd.random() < 0.10 and len(sc.notes) > 2:   # música/frase de 1..3 notas
            sc.notes = sc.notes[:rnd.randrange(1, min(4, len(sc.notes)))]
        try:
            labs += [vary_copt(x[1], rnd) for x in L.score_to_labels(sc)[1]]
        except Exception:
            pass
    return labs


class _FastQ:
    """Perguntas compiladas (uma regex por pergunta) com cache por (pergunta, label)."""

    def __init__(self, qs):
        self.rx = {}
        for n, ps in qs.qs.items():
            alts = [x for p in ps for x in p.split(",") if x]
            self.rx[n] = re.compile("(?:" + "|".join("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in a) for a in alts) + ")\\Z", re.S)
        self.cache = {}

    def m(self, n, i, lab):
        k = (n, i)
        r = self.cache.get(k)
        if r is None:
            r = self.cache[k] = bool(self.rx[n].match(lab))
        return r


def _leaf(tree, fq, i, lab):
    if tree.leaf_only:
        return H.Tree.leaf_index(tree.leaf_only)
    idx = 0
    while True:
        nd = tree.nodes[idx]
        nxt = nd.yes if fq.m(nd.question, i, lab) else nd.no
        if isinstance(nxt, str):
            return H.Tree.leaf_index(nxt)
        idx = nxt


def _trees(v, name):
    if name == "DUR":
        return [v.duration_tree], v.duration_qs
    s = v.streams[name]
    return s.trees, s.questions


def _all_leaves(tr):
    if tr.leaf_only is not None:
        return {H.Tree.leaf_index(tr.leaf_only)}
    out = set()
    for nd in tr.nodes.values():
        for ch in (nd.no, nd.yes):
            if isinstance(ch, str):
                out.add(H.Tree.leaf_index(ch))
    return out


def leaf_coverage(voice, n_scores=3000, seed=7, parts=("MGC", "BAP", "DUR", "LF0"), labs=None):
    """{stream: (alcancadas, total, pct, por_estado)} – folhas que os labels do
    gerador conseguem atingir.

    As folhas não alcançadas recebem no `transplant` a média das vizinhas (ou a
    média global), o que dá espectros genéricos – é a principal fonte de voz
    "borrada"/suja no CeVIO.  Quanto mais alto este número, mais limpa a voz.
    """
    if labs is None:
        labs = random_labels(n_scores, seed)
    out = {}
    for name in parts:
        if name != "DUR" and name not in voice.streams:
            continue
        to, qs = _trees(voice, name)
        fq = _FastQ(qs)
        tc = tl = 0
        per = []
        for tr in to:
            if tr.leaf_only is not None:
                tl += 1; tc += 1; per.append((1, 1)); continue
            L = _all_leaves(tr)
            R = {_leaf(tr, fq, i, l) for i, l in enumerate(labs)}
            a, b = len(R & L), len(L)
            tc += a; tl += b; per.append((a, b))
        out[name] = (tc, tl, 100.0 * tc / max(tl, 1), per)
    return out


# ------------------------------------------------------------------ mistura de folhas
def _mix(rows, w, nvec, msd):
    w = np.asarray(w, float); w = w / w.sum()
    mean, var = rows[:, :nvec], rows[:, nvec:2 * nvec]
    m = (w[:, None] * mean).sum(0)
    v = (w[:, None] * (var + mean ** 2)).sum(0) - m ** 2
    out = np.concatenate([m, np.maximum(v, 1e-6)])
    if msd:
        out = np.append(out, (w * rows[:, -1]).sum())
    return out


def _under(tree):
    par, sets = {}, {}

    def rec(i):
        if i in sets:
            return sets[i]
        nd = tree.nodes[i]; s = set()
        for ch in (nd.no, nd.yes):
            if isinstance(ch, str):
                s.add(H.Tree.leaf_index(ch))
            else:
                par[ch] = i; s |= rec(ch)
        sets[i] = s
        return s
    rec(0)
    return par, sets


def _transplant(opdfs, dpdfs, trees, pairs, nvec, msd):
    new, stats = [], []
    for s, (op, c) in enumerate(zip(opdfs, pairs)):
        dp = dpdfs[min(s, len(dpdfs) - 1)]
        by = collections.defaultdict(list)
        for (a, b), n in c.items():
            by[a].append((b, n))
        out = np.array(op, dtype=np.float64, copy=True)
        cov = np.zeros(len(op), bool)
        for a, lst in by.items():
            out[a - 1] = _mix(np.array([dp[b - 1] for b, _ in lst]), [n for _, n in lst], nvec, msd)
            cov[a - 1] = True
        tr = trees[s]
        if tr.leaf_only is None:
            par, sets = _under(tr)
            leafnode = {}
            for i, nd in tr.nodes.items():
                for ch in (nd.no, nd.yes):
                    if isinstance(ch, str):
                        leafnode[H.Tree.leaf_index(ch)] = i
            for l in np.where(~cov)[0] + 1:
                i = leafnode.get(int(l))
                if i is None or i not in sets:
                    # folha órfã: a árvore do .tsvoice do CeVIO chega a referenciar outra folha no seu
                    # lugar (ex.: techno-sp m605 tem a folha 301 sem nó-pai e a 302 duplicada). É
                    # inalcançável pela travessia, mantém-se os valores originais do base.
                    continue
                while True:
                    cl = [x for x in sets[i] if cov[x - 1]]
                    if cl or i not in par:
                        break
                    i = par[i]
                if cl:
                    out[l - 1] = np.average(out[[x - 1 for x in cl]], axis=0, weights=[sum(n for _, n in by[x]) for x in cl])
        new.append(out); stats.append((int(cov.sum()), len(op)))
    return new, stats


def _wmedian(vals, w):
    o = np.argsort(vals); v = np.asarray(vals)[o]; c = np.cumsum(np.asarray(w)[o])
    return float(v[np.searchsorted(c, c[-1] / 2)])


def _pdf_bytes(lst):
    return struct.pack("<%di" % len(lst), *[len(x) for x in lst]) + b"".join(np.ascontiguousarray(x, "<f4").tobytes() for x in lst)



# ------------------------------------------------------------------ mapeamento com alinhamento temporal ("warp")
SILENT_PHONES = ("sil", "pau", "br")
_CENTER = re.compile(r"^[^@]*@[^^]*\^[^-]*-([^+]*)\+")


def _is_silent_label(lab):
    m = _CENTER.match(lab)
    return bool(m) and m.group(1) in SILENT_PHONES


VOWEL_PHONES = ("a", "i", "u", "e", "o", "N")


def _center_phone(lab):
    m = _CENTER.match(lab)
    return m.group(1) if m else ""


def _silent_by_path(tree, fq, labs):
    """Folhas debaixo do ramo 'sim' de uma pergunta que só aceita fonema central sil/pau/br
    (apanha também as folhas que nenhum label do gerador alcança)."""
    probe = next(l for l in labs if _center_phone(l) not in SILENT_PHONES)
    cen = _center_phone(probe)
    sub = lambda ph: probe.replace(f"-{cen}+", f"-{ph}+", 1)
    sil_probes = [sub(p) for p in SILENT_PHONES]; sp_probes = [sub(p) for p in ("a", "k", "s", "m", "n")]
    silq = {}
    for n, rx in fq.rx.items():
        silq[n] = any(rx.match(x) for x in sil_probes) and not any(rx.match(x) for x in sp_probes)
    out = set()
    if tree.leaf_only:
        return out

    def rec(i, flag):
        nd = tree.nodes[i]
        for ch, yes in ((nd.yes, True), (nd.no, False)):
            f = flag or (yes and silq.get(nd.question, False))
            if isinstance(ch, str):
                if f:
                    out.add(H.Tree.leaf_index(ch))
            else:
                rec(ch, f)
    rec(0, False)
    return out


def _log_rms(cep, alpha=0.55, n=256):
    """ln da potência RMS da envolvente espectral de coeficientes mel-cepstrais (LN_GAIN: c0 = ln do ganho)."""
    w = np.linspace(1e-4, np.pi, n)
    wt = w + 2 * np.arctan2(alpha * np.sin(w), 1 - alpha * np.cos(w))
    basis = np.cos(np.outer(wt, np.arange(cep.shape[1])))
    ls = cep @ basis.T                      # (folhas, n) log-espectro
    return 0.5 * np.log(np.mean(np.exp(2 * ls), axis=1) + 1e-30)


def _fallback(out, cov, counts, tree, silent=None):
    """Folhas não alcançadas: média (ponderada pelas contagens) das folhas irmãs já preenchidas."""
    if tree.leaf_only is not None:
        return
    par, sets = _under(tree)
    leafnode = {}
    for i, nd in tree.nodes.items():
        for ch in (nd.no, nd.yes):
            if isinstance(ch, str):
                leafnode[H.Tree.leaf_index(ch)] = i
    for l in np.where(~cov)[0] + 1:
        i = leafnode[l]
        while True:
            cl = [x for x in sets[i] if cov[x - 1] and not (silent is not None and silent[x - 1])]
            if cl or i not in par:
                break
            i = par[i]
        if cl:
            out[l - 1] = np.average(out[[x - 1 for x in cl]], axis=0, weights=[counts[x - 1] for x in cl])


def _warp_matrix(db, dd):
    """W[s,k] = fracção do estado s da base (durações db) que cai sobre o estado k da voz treinada (durações dd),
    ambos normalizados ao fonema inteiro."""
    eb = np.concatenate([[0], np.cumsum(db)]) / max(db.sum(), 1e-6)
    ed = np.concatenate([[0], np.cumsum(dd)]) / max(dd.sum(), 1e-6)
    ns = len(db)
    W = np.zeros((ns, ns))
    for s in range(ns):
        for k in range(ns):
            ov = min(eb[s + 1], ed[k + 1]) - max(eb[s], ed[k])
            if ov > 0:
                W[s, k] = ov
        t = W[s].sum()
        W[s] = W[s] / t if t > 0 else np.eye(ns)[s]
    return W


def _transplant_warp(sm, sd, to, td, fo, fd, labs, dur_o, dur_d, dfo, dfd, nvec, log=print, delta_scale=False):
    """Cada estado s do CeVIO recebe o que a voz treinada tem no *mesmo instante relativo do fonema*
    (as durações de ambos são usadas só para alinhar no tempo; as durações finais continuam as do CeVIO).
    Devolve (lista de arrays por estado, contagens por folha)."""
    ns = len(to)
    N = len(labs)
    A = np.zeros((N, ns), np.int32); B = np.zeros((N, ns), np.int32)
    for i, lab in enumerate(labs):
        for s in range(ns):
            A[i, s] = _leaf(to[s], fo, i, lab); B[i, s] = _leaf(td[min(s, len(td) - 1)], fd, i, lab)
    # durações (por label) -> matrizes W (cache por par de folhas)
    DO = np.array([_leaf(dur_o[0], dfo, i, lab) for i, lab in enumerate(labs)])
    DD = np.array([_leaf(dur_d[0], dfd, i, lab) for i, lab in enumerate(labs)])
    cache = {}
    qd = np.ones(N)
    if delta_scale:  # a voz treinada leva q vezes mais quadros que o CeVIO neste fonema -> as derivadas escalam com q
        sb = dur_o[1][DO - 1][:, :ns].sum(1); sdd = dur_d[1][DD - 1][:, :ns].sum(1)
        qd = np.clip(sdd / np.maximum(sb, 1e-6), 0.5, 2.0)
    vl = nvec // 3
    SC = np.concatenate([np.ones((N, vl)), qd[:, None] * np.ones((N, vl)), (qd ** 2)[:, None] * np.ones((N, vl))], axis=1)
    Wl = np.zeros((N, ns, ns))
    for i in range(N):
        k = (DO[i], DD[i])
        w = cache.get(k)
        if w is None:
            w = cache[k] = _warp_matrix(dur_o[1][DO[i] - 1][:ns], dur_d[1][DD[i] - 1][:ns])
        Wl[i] = w
    S1 = [np.zeros((len(sm.pdfs[s]), nvec)) for s in range(ns)]
    S2 = [np.zeros((len(sm.pdfs[s]), nvec)) for s in range(ns)]
    cnt = [np.zeros(len(sm.pdfs[s])) for s in range(ns)]
    silc = [np.zeros(len(sm.pdfs[s])) for s in range(ns)]
    vowc = [np.zeros(len(sm.pdfs[s])) for s in range(ns)]
    conc = [np.zeros(len(sm.pdfs[s])) for s in range(ns)]
    is_sil = np.array([_is_silent_label(l) for l in labs], float)
    is_vow = np.array([_center_phone(l) in VOWEL_PHONES for l in labs], float)
    is_con = 1.0 - is_vow - is_sil
    pathsil = [_silent_by_path(to[s], fo, labs) for s in range(ns)]
    pd = [np.asarray(sd.pdfs[min(k, len(sd.pdfs) - 1)], dtype=np.float64) for k in range(ns)]
    for a in range(0, N, 8000):
        sl = slice(a, min(N, a + 8000))
        sc_ = SC[sl]
        rows_m = [pd[k][B[sl, k] - 1][:, :nvec] * sc_ for k in range(ns)]
        rows_v = [pd[k][B[sl, k] - 1][:, nvec:2 * nvec] * sc_ ** 2 for k in range(ns)]
        for s in range(ns):
            w = Wl[sl, s, :]
            m = sum(w[:, k, None] * rows_m[k] for k in range(ns))
            e2 = sum(w[:, k, None] * (rows_v[k] + rows_m[k] ** 2) for k in range(ns))
            np.add.at(S1[s], A[sl, s] - 1, m); np.add.at(S2[s], A[sl, s] - 1, e2); np.add.at(cnt[s], A[sl, s] - 1, 1.0)
            np.add.at(silc[s], A[sl, s] - 1, is_sil[sl]); np.add.at(vowc[s], A[sl, s] - 1, is_vow[sl]); np.add.at(conc[s], A[sl, s] - 1, is_con[sl])
    new, stats, silent = [], [], []
    for s in range(ns):
        out = np.array(sm.pdfs[s], dtype=np.float64, copy=True)
        cov = cnt[s] > 0
        m = S1[s][cov] / cnt[s][cov][:, None]; e2 = S2[s][cov] / cnt[s][cov][:, None]
        out[cov, :nvec] = m; out[cov, nvec:2 * nvec] = np.maximum(e2 - m ** 2, 1e-6)
        sil = (cov & (silc[s] > 0.5 * np.maximum(cnt[s], 1))) | np.isin(np.arange(1, len(out) + 1), list(pathsil[s]))
        _fallback(out, cov, cnt[s], to[s], sil)
        # silêncio/pausa/respiração: fica o do CeVIO (a voz treinada traz ruído de respiração nestes fonemas)
        out[sil] = np.asarray(sm.pdfs[s], dtype=np.float64)[sil]
        new.append(out); stats.append((int(cov.sum()), len(out))); silent.append(sil)
    return new, cnt, stats, silent, vowc, conc

# ------------------------------------------------------------------ API
def transplant(base_path, generic_path, out_path, parts=DEFAULT_PARTS, n_scores=3000, seed=7, c0_offset=None,
               comment=None, log=print, warp=True, delta_scale=False, consonant_match=0.7):
    """Cria `out_path` (.tsvoice ou .htsvoice) = base (CeVIO) com as folhas da voz `generic_path`."""
    parts = tuple(p.lower() for p in parts)
    bad = [p for p in parts if p not in ALL_PARTS]
    if bad:
        raise ValueError(f"partes desconhecidas: {bad} (válidas: {ALL_PARTS})")
    base_hts = _as_hts_bytes(_read(base_path), base_path)
    gen_hts = _as_hts_bytes(_read(generic_path), generic_path)
    O, D = H.load_htsvoice(base_hts), H.load_htsvoice(gen_hts)
    if O.nstate != D.nstate:
        raise ValueError(f"nº de estados diferente: base {O.nstate}, voz {D.nstate}")
    hbase, htext, pos = _header_info(base_hts)
    data = bytearray(base_hts[hbase:])

    log(f"A gerar labels ({n_scores} partituras aleatórias)...")
    labs = random_labels(n_scores, seed)
    log(f"  {len(labs)} labels")

    want = [("DUR" if p == "dur" else p.upper()) for p in parts]
    patches = {}
    for name in want:
        if name != "DUR" and (name not in O.streams or name not in D.streams):
            log(f"  [aviso] {name} não existe nos dois modelos – ignorado"); continue
        to, qo = _trees(O, name); td, qd = _trees(D, name)
        fo, fd = _FastQ(qo), _FastQ(qd)
        if name in ("MGC", "BAP") and warp and "dur" not in parts:
            sm, sd = O.streams[name], D.streams[name]
            nvec = sm.vector_length * sm.nw
            dto, dqo = _trees(O, "DUR"); dtd, dqd = _trees(D, "DUR")
            new, cnt, st, silent, vowc, conc = _transplant_warp(sm, sd, to, td, fo, fd, labs, (dto[0], O.duration_pdfs), (dtd[0], D.duration_pdfs),
                                            _FastQ(dqo), _FastQ(dqd), nvec, log, delta_scale)
            if name == "MGC":
                off = c0_offset
                if off is None:
                    dif, w = [], []
                    for s_, x in enumerate(new):
                        c = np.where((vowc[s_] > 0) & ~silent[s_])[0]   # ganho calibrado nas vogais (mantém o volume do CeVIO)
                        # compara a energia real da envolvente (não só c0: c1..c49 também mudam o volume)
                        dif += list(_log_rms(np.asarray(sm.pdfs[s_])[c, :50]) - _log_rms(x[c, :50])); w += list(vowc[s_][c])
                    off = _wmedian(dif, w)
                log(f"  MGC: ganho c0 recalibrado em {off:+.3f}")
                for s_, (x, sil) in enumerate(zip(new, silent)):
                    x[~sil, 0] += off
                    if consonant_match > 0:
                        # consoantes: aproxima o nível de cada folha do nível do CeVIO (a voz treinada costuma ter
                        # explosões/fricativas muito fracas face à vogal, o que as faz soar "soltas" da vogal)
                        c = np.where((conc[s_] > 0.5 * np.maximum(cnt[s_], 1)) & (cnt[s_] > 0) & ~sil)[0]
                        if len(c):
                            d = _log_rms(np.asarray(sm.pdfs[s_])[c, :50]) - _log_rms(x[c, :50])
                            d = np.clip(d, -1.0, 3.5)
                            x[c, 0] += consonant_match * d
                        log(f"    estado {s_ + 1}: {len(c)} folhas de consoante ajustadas (ganho médio {float(np.mean(consonant_match * d)) if len(c) else 0:+.2f} ln)")
            patches[f"STREAM_PDF[{name}]"] = _pdf_bytes(new)
            log(f"  {name} (alinhado no tempo, durações do CeVIO mantidas): folhas alcançadas por estado {st}")
            continue
        pairs = [collections.Counter() for _ in to]
        for i, lab in enumerate(labs):
            for s in range(len(to)):
                pairs[s][(_leaf(to[s], fo, i, lab), _leaf(td[min(s, len(td) - 1)], fd, i, lab))] += 1
        if name == "DUR":
            ns = O.nstate
            new, st = _transplant([O.duration_pdfs], [D.duration_pdfs], to, pairs, ns, False)
            d = new[0]
            lo_hi_m = (float(O.duration_pdfs[:, :ns].min()), float(O.duration_pdfs[:, :ns].max()))
            lo_hi_v = (float(O.duration_pdfs[:, ns:].min()), float(O.duration_pdfs[:, ns:].max()))
            d[:, :ns] = np.clip(d[:, :ns], *lo_hi_m); d[:, ns:] = np.clip(d[:, ns:], *lo_hi_v)
            patches["DURATION_PDF"] = struct.pack("<i", len(d)) + d.astype("<f4").tobytes()
            vo, vn = O.duration_pdfs[:, ns:].sum(0), d[:, ns:].sum(0)
            if vn[-1] / vn.sum() > 0.5 and vo[-1] / vo.sum() < 0.3:
                log(f"  [AVISO] durações: o último estado concentra {vn[-1] / vn.sum():.0%} da variância (CeVIO original: {vo[-1] / vo.sum():.0%}). "
                    "Com o LF0 do CeVIO isto causa deriva de pitch em notas longas; prefira sem 'dur'.")
        else:
            sm, sd = O.streams[name], D.streams[name]
            nvec = sm.vector_length * sm.nw
            new, st = _transplant(sm.pdfs, sd.pdfs, to, pairs, nvec, sm.is_msd)
            if name == "MGC":
                off = c0_offset
                if off is None:
                    dif, w = [], []
                    for s, c in enumerate(pairs):
                        for (a, b), n in c.items():
                            dif.append(float(sm.pdfs[s][a - 1][0] - sd.pdfs[min(s, len(sd.pdfs) - 1)][b - 1][0])); w.append(n)
                    off = _wmedian(dif, w)
                log(f"  MGC: ganho c0 recalibrado em {off:+.3f}")
                for x in new:
                    x[:, 0] += off
            patches[f"STREAM_PDF[{name}]"] = _pdf_bytes(new)
        log(f"  {name}: folhas alcançadas por estado {st}")

    for key, blob in patches.items():
        (a, b), = pos[key]
        if len(blob) != b - a + 1:
            raise ValueError(f"{key}: tamanho {len(blob)} != {b - a + 1}")
        data[a:b + 1] = blob

    head = htext
    if comment is None:
        comment = "TSVOICE transplant (" + ",".join(p.upper() for p in parts) + ")"
    head = re.sub(r"COMMENT:[^\n]*", lambda m: "COMMENT:" + comment, head, count=1)
    out = head.encode("utf-8") + bytes(data)
    if out_path.lower().endswith(".tsvoice"):
        out = tsformat.htsvoice_to_tsvoice(out)
    with open(out_path, "wb") as f:
        f.write(out)
    log(f"-> {out_path}")
    return out_path
