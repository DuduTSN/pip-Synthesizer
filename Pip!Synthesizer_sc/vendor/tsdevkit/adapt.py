"""Fine-tuning de um voicebank existente por adaptação MAP das PDFs das folhas (árvores mantidas).

Fluxo: wav+partitura -> labels (formato SVSS) -> alinhamento forçado usando o PRÓPRIO modelo
       -> estatísticas por (stream, estado, folha) -> MAP:  mu' = (tau*mu + sum x)/(tau + n)
Também adapta durações e o peso voiced/unvoiced do LF0. O stream VIB não é alterado.

LIMITAÇÃO IMPORTANTE: as features extraídas aqui (WORLD/YIN + mel-cepstrum) têm que estar no mesmo
"domínio" das do modelo original. O analisador original do CS é desconhecido; `domain_report` compara
estatísticas globais para avisar de desencontros (ganho, escala de BAP, etc.).
"""
from __future__ import annotations
import numpy as np

from .htsvoice import HTSVoice, traverse
from . import features as F
from .train import (NSTATE, TrainConfig, Utt, viterbi_lr, _gauss_ll, path_to_cuts, finish_segs, utt_observations)


def align_with_voice(utts, voice: HTSVoice, cfg: TrainConfig, log=print):
    D = cfg.align_dims
    sm = voice.streams["MGC"]
    for u in utts:
        mu, var = [], []
        for seg_i, (ui, lb) in enumerate(u.labels):
            for s in range(NSTATE):
                leaf = traverse(sm.trees[s], sm.questions, lb)
                mu.append(sm.mean(s, leaf)[:D]); var.append(sm.var(s, leaf)[:D])
        mu, var = np.array(mu, float), np.maximum(np.array(var, float), 1e-4)
        X = u.feat["mgc"][:, :D]
        ll = _gauss_ll(X, mu, var)
        path = viterbi_lr(ll)
        u._pred_c0 = mu[path, 0]
        path_to_cuts(u, path)
        finish_segs(u)
        log(f"  {u.name}: ll/quadro {ll[np.arange(len(path)), path].mean():.2f}")
    return utts


def domain_report(utts, voice: HTSVoice) -> list:
    """Compara médias globais das features com as do modelo (média ponderada simples das folhas)."""
    msgs = []
    sm = voice.streams["MGC"]
    data = np.concatenate([u.feat["mgc"] for u in utts])
    allm = np.concatenate([p[:, :sm.vector_length] for p in sm.pdfs])
    d0 = data[:, 0].mean() - allm[:, 0].mean()
    msgs.append(f"c0 médio (indicativo; modelo = média de todas as folhas, inclui silêncio): dados {data[:, 0].mean():.2f} vs modelo {allm[:, 0].mean():.2f}")
    if sm.available_range is not None and len(sm.available_range) >= 2 * sm.vector_length:
        ar = sm.available_range
        lo, hi = ar[:sm.vector_length], ar[sm.vector_length:2 * sm.vector_length]
        out = ((data < lo - 1) | (data > hi + 1)).mean()
        msgs.append(f"MGC fora do AVAILABLE_RANGE do modelo: {100 * out:.1f}% dos valores")
    if "BAP" in voice.streams:
        bm = np.concatenate([u.feat["bap"] for u in utts]).mean(0)
        mm = np.concatenate([p[:, :voice.streams['BAP'].vector_length] for p in voice.streams['BAP'].pdfs]).mean(0)
        msgs.append(f"BAP média (dados vs modelo, banda 0/10/20): {bm[0]:.2f}/{bm[10]:.2f}/{bm[-2]:.2f}  vs  {mm[0]:.2f}/{mm[10]:.2f}/{mm[-2]:.2f}")
    return msgs


def adapt_voice(voice: HTSVoice, utts, cfg: TrainConfig, tau=None, gain_offset="auto", log=print) -> HTSVoice:
    tau = {"MGC": 20.0, "LF0": 20.0, "BAP": 20.0, "DUR": 5.0, **(tau or {})}
    log("[1/3] alinhamento forçado com o modelo")
    if gain_offset == "auto":
        # 1ª passagem só para estimar o desvio de nível (c0) entre dados e modelo nos quadros voiced
        align_with_voice(utts, voice, cfg, lambda *a: None)
        diffs = np.concatenate([(u._pred_c0 - u.feat["mgc"][:, 0])[u.feat["f0"] > 0] for u in utts])
        gain_offset = float(np.median(diffs))
        log(f"  ganho automático: c0 += {gain_offset:+.2f}")
    if gain_offset:
        for u in utts:
            u.feat = dict(u.feat); u.feat["mgc"] = u.feat["mgc"].copy(); u.feat["mgc"][:, 0] += gain_offset
    align_with_voice(utts, voice, cfg, log)
    for m in domain_report(utts, voice):
        log("  " + m)
    log("[2/3] estatísticas por folha")
    acc = {}
    dacc = {}
    for u in utts:
        T = len(u.feat["mgc"])
        O, voiced = utt_observations(u, cfg)
        for name in ("MGC", "LF0", "BAP"):
            sm = voice.streams[name]
            cache = {}
            for k, sg in enumerate(u.segs):
                c0 = sg.state_frames.cumsum() - sg.state_frames
                # início do fonema em quadros
                start = int(np.where(u.frame_seg == k)[0][0])
                pos = start
                for s in range(NSTATE):
                    n = int(sg.state_frames[s])
                    if n == 0:
                        continue
                    key = (s, sg.label)
                    if key not in cache:
                        cache[key] = traverse(sm.trees[s], sm.questions, sg.label)
                    leaf = cache[key]
                    ob = O[name][pos:pos + n]
                    a = acc.setdefault((name, s, leaf), [0.0, 0.0, 0.0, 0.0])
                    a[3] += n
                    if name == "LF0":
                        ob = ob[voiced[pos:pos + n]]
                    if len(ob):
                        a[0] = a[0] + len(ob)
                        a[1] = a[1] + ob.sum(0)
                        a[2] = a[2] + (ob ** 2).sum(0)
                    pos += n
        for k, sg in enumerate(u.segs):
            leaf = traverse(voice.duration_tree, voice.duration_qs, sg.label)
            d = dacc.setdefault(leaf, [0, 0.0, 0.0])
            x = sg.state_frames.astype(float)
            d[0] += 1; d[1] = d[1] + x; d[2] = d[2] + x ** 2
    log("[3/3] atualização MAP")
    import copy
    nv = copy.deepcopy(voice)
    n_upd = 0
    for (name, s, leaf), (n, s1, s2, nall) in acc.items():
        sm = nv.streams[name]
        row = sm.pdfs[s][leaf - 1]
        nwv = sm.vector_length * sm.nw
        mu0, var0 = row[:nwv].astype(float), row[nwv:2 * nwv].astype(float)
        t = tau[name]
        if n > 0:
            mu = (t * mu0 + s1) / (t + n)
            m2 = (t * (var0 + mu0 ** 2) + s2) / (t + n)
            var = np.maximum(m2 - mu ** 2, 0.1 * var0)
            row[:nwv] = mu; row[nwv:2 * nwv] = var
        if sm.is_msd:
            w0 = float(row[-1])
            row[-1] = (t * w0 + n) / (t + nall)
        n_upd += 1
    ns = NSTATE
    for leaf, (n, s1, s2) in dacc.items():
        row = nv.duration_pdfs[leaf - 1]
        mu0, var0 = row[:ns].astype(float), row[ns:].astype(float)
        t = tau["DUR"]
        mu = (t * mu0 + s1) / (t + n)
        m2 = (t * (var0 + mu0 ** 2) + s2) / (t + n)
        row[:ns] = mu; row[ns:] = np.maximum(m2 - mu ** 2, 1.0)
    log(f"  {n_upd} folhas de espectro/F0/BAP e {len(dacc)} folhas de duração atualizadas")
    return nv
