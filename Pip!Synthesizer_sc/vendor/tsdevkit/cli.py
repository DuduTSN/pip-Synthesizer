"""CLI do TSDevKit.   python -m tsdevkit <comando> ...   (ver `python -m tsdevkit -h`)"""
from __future__ import annotations
import argparse
import glob
import json
import os
import sys
import numpy as np


def _read(p):
    with open(p, "rb") as f:
        return f.read()


def _write(p, b):
    with open(p, "wb") as f:
        f.write(b)


def load_voice_any(path):
    from . import tsformat, htsvoice
    b = _read(path)
    if path.lower().endswith(".tsvoice"):
        b = tsformat.tsvoice_to_htsvoice(b)
    return htsvoice.load_htsvoice(b), b


def save_voice_any(voice, path):
    from . import tsformat, htsvoice
    b = htsvoice.save_htsvoice(voice)
    if path.lower().endswith(".tsvoice"):
        b = tsformat.htsvoice_to_tsvoice(b)
    _write(path, b)


def cmd_convert(a):
    from . import tsformat
    b = _read(a.input)
    if a.input.lower().endswith(".tsvoice"):
        out = a.output or os.path.splitext(a.input)[0] + ".htsvoice"
        _write(out, tsformat.tsvoice_to_htsvoice(b))
    elif a.input.lower().endswith(".htsvoice"):
        out = a.output or os.path.splitext(a.input)[0] + ".tsvoice"
        _write(out, tsformat.htsvoice_to_tsvoice(b))
    else:
        sys.exit("extensão deve ser .tsvoice ou .htsvoice")
    print("escrito:", out)


def cmd_info(a):
    v, _ = load_voice_any(a.voice)
    g = v.globals
    print(f"{g.get('COMMENT', '')}  |  {v.fs} Hz, quadro {v.frame_period} amostras ({1000 * v.frame_period / v.fs:.1f} ms), {v.nstate} estados")
    print("formato de label:", g.get("FULLCONTEXT_FORMAT"), g.get("FULLCONTEXT_VERSION"))
    print(f"duração: {len(v.duration_pdfs)} folhas, {len(v.duration_qs.qs)} perguntas")
    for n, s in v.streams.items():
        print(f"{n}: dim {s.vector_length}, MSD={s.is_msd}, janelas {s.nw}, folhas por estado {[len(p) for p in s.pdfs]}, {len(s.questions.qs)} perguntas")
    extra = [l.split(':')[0] for l in v.header_lines if l.startswith(("USE_VOICE", "SLUR"))]
    if extra:
        print("extensões no cabeçalho:", ", ".join(extra))


def cmd_dump(a):
    v, _ = load_voice_any(a.voice)
    os.makedirs(a.outdir, exist_ok=True)
    meta = dict(globals=v.globals, header=[l for l in v.header_lines if l and not l.startswith("[POSITION")])
    json.dump(meta, open(os.path.join(a.outdir, "header.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    np.save(os.path.join(a.outdir, "duration_pdfs.npy"), v.duration_pdfs)
    json.dump(v.duration_qs.qs, open(os.path.join(a.outdir, "duration_questions.json"), "w"), indent=0)
    for n, s in v.streams.items():
        for i, p in enumerate(s.pdfs):
            np.save(os.path.join(a.outdir, f"{n}_s{i + 2}_pdfs.npy"), p)
        json.dump(s.questions.qs, open(os.path.join(a.outdir, f"{n}_questions.json"), "w"), indent=0)
        with open(os.path.join(a.outdir, f"{n}_trees.txt"), "w") as f:
            from .htsvoice import format_tree_block
            f.write(format_tree_block({}, s.trees))
    print("exportado para", a.outdir)


def _score(path):
    from .train import load_score
    return load_score(path)


def cmd_labels(a):
    from .labels import score_to_labels
    sc = _score(a.score)
    units, lb = score_to_labels(sc)
    with open(a.output, "w", encoding="utf-8") as f:
        for ui, l in lb:
            f.write(l + "\n")
    print(f"{len(lb)} labels -> {a.output}")


def cmd_check(a):
    """Cobertura: que fração das perguntas do voicebank dispara com labels gerados de partituras aleatórias."""
    import random
    from . import score as S, labels as L, htsvoice as H
    v, _ = load_voice_any(a.voice)
    rnd = random.Random(1)
    kana = [k for k in S.KANA if k not in "をゐゑっ"]
    labs = []
    for _ in range(a.songs):
        sc = S.Score(rnd.choice([80, 100, 120, 150]), rnd.choice([(4, 4), (3, 4), (2, 4)]), rnd.randrange(12))
        p = rnd.randrange(52, 72)
        for ph in range(rnd.randrange(2, 5)):
            for n in range(rnd.randrange(2, 10)):
                p = max(48, min(84, p + rnd.choice([-5, -2, -1, 0, 1, 2, 3, 5])))
                sc.notes.append(S.Note(p, rnd.choice([0.5, 1, 1, 2, 3]), "ー" if rnd.random() < 0.1 else rnd.choice(kana)))
            sc.notes.append(S.Note(None, rnd.choice([0.5, 1]), "R"))
        labs += [x[1] for x in L.score_to_labels(sc)[1]]
    qs = {}
    qs.update(v.duration_qs.qs)
    for s in v.streams.values():
        qs.update(s.questions.qs)
    qo = H.QuestionSet(qs)
    never = [n for n in qs if not any(qo.match(n, l) for l in labs)]
    print(f"{len(qs)} perguntas; {len(never)} nunca verdadeiras em {len(labs)} labels ({100 * (1 - len(never) / len(qs)):.1f}% alcançáveis)")
    if a.list:
        for n in never:
            print("  ", n)
    if a.leaves:
        from .transplant import leaf_coverage
        print("\nfolhas alcançadas (as não alcançadas recebem média das vizinhas -> voz borrada):")
        for name, (tc, tl, pct, per) in leaf_coverage(v, n_scores=a.songs, parts=("MGC", "BAP", "DUR", "LF0")).items():
            print(f"   {name}: {tc}/{tl} ({pct:.1f}%)   por estado: " +
                  " ".join(f"{x}/{y}" for x, y in per))


def cmd_synth(a):
    from scipy.io import wavfile
    from . import labels as L, engine as E, vocoder as V
    v, _ = load_voice_any(a.voice)
    sc = _score(a.score)
    units, lb = L.score_to_labels(sc)
    par = E.Synthesizer(v).generate(units, lb, sc.sec_per_quarter(), use_vib=a.vib)
    f0 = E.params_to_f0(par)
    if a.transpose:
        f0 = f0 * 2 ** (a.transpose / 12)
    bap = par.get("bap")
    y = V.synthesize(f0, par["mgc"], bap, v.fs, v.frame_period, alpha=float(v.streams["MGC"].option_alpha()) if hasattr(v.streams["MGC"], "option_alpha") else 0.55)
    y = y / max(np.abs(y).max(), 1e-9) * 0.85
    wavfile.write(a.output, v.fs, (y * 32767).astype(np.int16))
    if a.params:
        np.savez(a.params, f0=f0, mgc=par["mgc"], bap=bap, lf0=par["lf0"])
    print(f"{len(y) / v.fs:.2f}s -> {a.output}")


def _items(folder):
    its = []
    for w in sorted(glob.glob(os.path.join(folder, "*.wav"))):
        base = w[:-4]
        for ext in (".json", ".ust"):
            if os.path.exists(base + ext):
                its.append((w, base + ext)); break
        else:
            print("  (ignorado, sem partitura .json/.ust):", os.path.basename(w))
    if not its:
        sys.exit("nenhum par wav+partitura em " + folder)
    return its


def _cfg(a, voice=None):
    from .train import TrainConfig
    c = TrainConfig(force_fallback_analysis=a.fallback_analysis, comment=getattr(a, "name", "TSDEVKIT voice"))
    if getattr(a, "mdl", None):
        c.mdl = a.mdl
    if getattr(a, "align_iters", None) is not None:
        c.align_iters = a.align_iters
    if getattr(a, "var_floor", None) is not None:
        c.var_floor_frac = a.var_floor
    if getattr(a, "min_occ", None):
        for k, v in (x.split("=", 1) for x in a.min_occ):
            if k in c.min_occ:
                c.min_occ[k] = float(v)
    if getattr(a, "static_align", False):
        c.align_windows = False
    if voice is not None:
        c.fs, c.frame_period = voice.fs, voice.frame_period
        c.n_mgc, c.n_bap = voice.streams["MGC"].vector_length, voice.streams["BAP"].vector_length
    return c


def cmd_train(a):
    from . import train as T
    cfg = _cfg(a)
    items = _items(a.data)
    print(f"{len(items)} enunciados")
    utts = T.load_dataset(items, cfg)
    v = T.train_voice(utts, cfg)
    save_voice_any(v, a.output)
    print("voicebank ->", a.output)


def cmd_finetune(a):
    from . import train as T, adapt as A
    v, _ = load_voice_any(a.voice)
    cfg = _cfg(a, v)
    items = _items(a.data)
    utts = T.load_dataset(items, cfg)
    go = "auto" if a.gain_offset is None else a.gain_offset
    nv = A.adapt_voice(v, utts, cfg, tau={"MGC": a.tau, "LF0": a.tau, "BAP": a.tau}, gain_offset=go)
    save_voice_any(nv, a.output)
    print("voicebank ->", a.output)


def cmd_transplant(a):
    from . import transplant as T
    parts = tuple(x for x in a.parts.replace(" ", "").split(",") if x)
    T.transplant(a.base, a.voice, a.output, parts=parts, n_scores=a.scores, c0_offset=a.c0_offset, consonant_match=a.consonants)


def cmd_features(a):
    from . import features as F
    for w, _ in _items(a.data):
        d = F.extract(w, force_fallback=a.fallback_analysis)
        print(os.path.basename(w), {k: v.shape for k, v in d.items()})


def cmd_qc(a):
    """Qualidade do dataset: erros que estragam a voz + relatório."""
    from . import quality as Q
    rows = Q.run(a.data, target_fs=a.fs, verbose=not a.quiet)
    print("\n" + Q.summary(rows))
    if a.report:
        import csv
        cols = ["file", "sr", "channels", "dur_s", "score_dur_s", "expect_s", "dur_delta_pct",
                "peak_dbfs", "rms_dbfs", "crest_db", "clip_pct", "dc", "silence_pct",
                "spread_db", "noise_dbfs", "notes", "rests", "phones", "tempo", "n_err", "n_warn"]
        with open(a.report, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print("relatório ->", a.report)
    bad = [r for r in rows if r["n_err"]]
    if bad:
        print(f"\n{len(bad)} ficheiro(s) com ERROS – corrija antes de treinar.")
        if a.strict:
            sys.exit(1)
    elif a.fix:
        out = a.out or os.path.join(a.data, "limpo")
        done = Q.clean(a.data, out, target_fs=a.fs)
        print(f"\n{len(done)} ficheiro(s) limpos (mono, {a.fs} Hz, sem DC) -> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tsdevkit", description="TSDevKit – ferramentas para voicebanks HTS (.tsvoice/.htsvoice)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("convert", help=".tsvoice <-> .htsvoice"); p.add_argument("input"); p.add_argument("-o", "--output"); p.set_defaults(f=cmd_convert)
    p = sp.add_parser("info", help="resumo do modelo"); p.add_argument("voice"); p.set_defaults(f=cmd_info)
    p = sp.add_parser("dump", help="exporta PDFs/perguntas/árvores"); p.add_argument("voice"); p.add_argument("outdir"); p.set_defaults(f=cmd_dump)
    p = sp.add_parser("labels", help="partitura -> labels full-context"); p.add_argument("score"); p.add_argument("-o", "--output", default="out.lab"); p.set_defaults(f=cmd_labels)
    p = sp.add_parser("check", help="testa cobertura das perguntas do modelo"); p.add_argument("voice"); p.add_argument("--songs", type=int, default=40); p.add_argument("--list", action="store_true"); p.add_argument("--leaves", action="store_true", help="também mede a cobertura de folhas (limpeza no CeVIO)"); p.set_defaults(f=cmd_check)
    p = sp.add_parser("synth", help="voicebank + partitura -> wav"); p.add_argument("voice"); p.add_argument("score"); p.add_argument("-o", "--output", default="out.wav")
    p.add_argument("--transpose", type=float, default=0); p.add_argument("--vib", action="store_true", help="(experimental) usa stream VIB"); p.add_argument("--params"); p.set_defaults(f=cmd_synth)
    p = sp.add_parser("transplant", help="põe uma voz treinada (dudu/train/finetune) dentro de um .tsvoice do CeVIO")
    p.add_argument("base", help=".tsvoice original do CeVIO (fornece as árvores)"); p.add_argument("voice", help="voz treinada (.htsvoice/.tsvoice)")
    p.add_argument("-o", "--output", default="transplant.tsvoice"); p.add_argument("--parts", default="mgc,bap", help="mgc,bap,dur,lf0 (por omissão mgc,bap)")
    p.add_argument("--scores", type=int, default=3000, help="nº de partituras aleatórias para mapear folhas"); p.add_argument("--consonants", type=float, default=0.7, help="0..1: nível das consoantes (1 = como o CeVIO)"); p.add_argument("--c0-offset", type=float, default=None, help="ganho manual (por omissão: automático)")
    p.set_defaults(f=cmd_transplant)
    p = sp.add_parser("features", help="extrai e mostra features de uma pasta"); p.add_argument("data"); p.add_argument("--fallback-analysis", action="store_true"); p.set_defaults(f=cmd_features)
    p = sp.add_parser("qc", help="qualidade do dataset (clipping, DC, ruído, alinhamento com a partitura)")
    p.add_argument("data"); p.add_argument("--fs", type=int, default=48000); p.add_argument("--report", default=None, help="escreve CSV com as métricas")
    p.add_argument("--quiet", action="store_true"); p.add_argument("--strict", action="store_true", help="exit code 1 se houver erros")
    p.add_argument("--fix", action="store_true", help="escreve versões limpas (mono, fs alvo, sem DC) em --out")
    p.add_argument("-o", "--out", default=None, help="pasta de saída do --fix"); p.set_defaults(f=cmd_qc)
    p = sp.add_parser("train", help="treina voicebank do zero"); p.add_argument("data"); p.add_argument("-o", "--output", default="voice.htsvoice")
    p.add_argument("--name", default="TSDEVKIT voice"); p.add_argument("--mdl", type=float, default=1.0); p.add_argument("--fallback-analysis", action="store_true")
    p.add_argument("--align-iters", type=int, default=6, help="iterações de alinhamento (mais = fronteiras melhores, mais lento)")
    p.add_argument("--var-floor", type=float, default=None, help="piso de variância das folhas, fração da variância global (por omissão 0.01)")
    p.add_argument("--min-occ", action="append", metavar="STREAM=N", help="ocorrência mínima por folha/estado, ex. MGC=30 LF0=15 (repetível)")
    p.add_argument("--static-align", action="store_true", help="alinhamento só com coeficientes estáticos (mais rápido)")
    p.set_defaults(f=cmd_train)
    p = sp.add_parser("finetune", help="adapta (MAP) um voicebank existente"); p.add_argument("voice"); p.add_argument("data"); p.add_argument("-o", "--output", default="adapted.htsvoice")
    p.add_argument("--tau", type=float, default=20.0, help="peso do modelo original (maior = adapta menos)"); p.add_argument("--gain-offset", type=float, default=None)
    p.add_argument("--fallback-analysis", action="store_true"); p.set_defaults(f=cmd_finetune)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
