"""Qualidade dos dados de treino – o áudio sujo entra, a voz suja sai.

Mede por ficheiro (wav + partitura) tudo o que estraga um voicebank HTS:
clipping, offset DC, fundo de ruído, silêncio excessivo, falta de loudness
consistente, sample rate/canais errados e desalinhamento entre o áudio e a
partitura.  Serve o `python -m tsdevkit qc pasta/` e o notebook do Kaggle.

Nada aqui altera os tempos das notas: **não** se corta silêncio, porque o
gerador de labels espera `lead_sec` antes da 1.ª nota e `tail_sec` depois.
"""
from __future__ import annotations
import os
import glob
import math
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

# ------------------------------------------------------------------ pares
def find_pairs(folder: str):
    """[(wav, partitura)] – partitura é .json ou .ust com o mesmo nome."""
    out = []
    for w in sorted(glob.glob(os.path.join(folder, "*.wav"))):
        base = w[:-4]
        for ext in (".json", ".ust"):
            if os.path.exists(base + ext):
                out.append((w, base + ext))
                break
    return out


def score_duration(sc) -> float:
    """duração da partitura em segundos (só as notas)."""
    return sum(n.length for n in sc.notes) * sc.sec_per_quarter()


# ------------------------------------------------------------------ áudio
def read_wav(path: str):
    sr, x = wavfile.read(path)
    if x.dtype.kind == "i":
        y = x.astype(np.float64) / np.iinfo(x.dtype).max
    elif x.dtype.kind == "u":
        y = (x.astype(np.float64) - 128) / 128.0
    else:
        y = x.astype(np.float64)
    return sr, y


def _db(v):
    return 20.0 * math.log10(max(float(v), 1e-12))


def _frame_rms(x, fs, win=0.025, hop=0.010):
    n = max(int(win * fs), 8)
    h = max(int(hop * fs), 1)
    if len(x) < n:
        return np.array([np.sqrt(np.mean(x ** 2))])
    idx = np.arange(0, len(x) - n + 1, h)
    return np.array([np.sqrt(np.mean(x[i:i + n] ** 2)) for i in idx])


def analyse_wav(path: str) -> dict:
    """Métricas de um wav. Não lança: devolve `error` se não der para ler."""
    r = {"file": os.path.basename(path)}
    try:
        sr, y = read_wav(path)
    except Exception as e:                                   # pragma: no cover
        r["error"] = f"ilegível: {e}"
        return r
    if y.ndim > 1:
        r["channels"] = y.shape[1]
        y = y.mean(1)
    else:
        r["channels"] = 1
    r["sr"] = int(sr)
    r["dur_s"] = round(len(y) / sr, 3)
    if len(y) == 0:
        r["error"] = "vazio"
        return r

    peak = float(np.abs(y).max())
    r["peak_dbfs"] = round(_db(peak), 2)
    r["dc"] = float(y.mean())
    r["clip_pct"] = round(100.0 * float(np.mean(np.abs(y) >= 0.999)), 4)

    fr = _frame_rms(y, sr)
    fr = fr[fr > 0]
    rms = float(np.sqrt(np.mean(y ** 2)))
    r["rms_dbfs"] = round(_db(rms), 2)
    r["crest_db"] = round(_db(peak) - _db(rms), 2)
    if len(fr):
        r["noise_dbfs"] = round(_db(np.percentile(fr, 10)), 2)
        r["p10_dbfs"] = round(_db(np.percentile(fr, 10)), 2)
        r["p90_dbfs"] = round(_db(np.percentile(fr, 90)), 2)
        r["spread_db"] = round(r["p90_dbfs"] - r["p10_dbfs"], 2)
        r["silence_pct"] = round(100.0 * float(np.mean(fr < 10 ** (-60 / 20))), 1)
    else:
        r["noise_dbfs"] = r["p10_dbfs"] = r["p90_dbfs"] = r["spread_db"] = 0.0
        r["silence_pct"] = 100.0
    return r


# ------------------------------------------------------------------ par
def analyse_pair(wav: str, scp: str, lead_sec=0.3, tail_sec=0.4, target_fs=48000) -> dict:
    r = analyse_wav(wav)
    r["score"] = os.path.basename(scp)
    if r.get("error"):
        return r
    try:
        from .train import load_score
        from .score import lyric_to_phones
        sc = load_score(scp)
    except Exception as e:
        r["error"] = f"partitura ilegível: {e}"
        return r

    sd = score_duration(sc)
    r["score_dur_s"] = round(sd, 3)
    r["notes"] = len(sc.notes)
    r["rests"] = sum(1 for n in sc.notes if n.pitch is None)
    r["tempo"] = round(float(sc.tempo), 1)
    r["expect_s"] = round(sd + lead_sec + tail_sec, 3)

    bad = []
    n_phones = 0
    for i, n in enumerate(sc.notes):
        if n.pitch is None:
            continue
        try:
            n_phones += len(lyric_to_phones(n.lyric or "R"))
        except Exception as e:
            bad.append(f"nota {i + 1} ({n.lyric!r}): {e}")
    r["phones"] = n_phones
    if bad:
        r["bad_lyrics"] = bad[:5]
    r["dur_delta_pct"] = round(100.0 * (r["dur_s"] - r["expect_s"]) / max(r["expect_s"], 1e-6), 1)
    return r


def problems(r: dict, target_fs=48000, max_silence_pct=60.0, min_spread_db=6.0) -> list:
    """[(nivel, msg)] – nivel 'erro' impede o treino, 'aviso' degrada-o."""
    p = []
    if r.get("error"):
        return [("erro", r["error"])]
    if r.get("bad_lyrics"):
        p.append(("erro", "letras inválidas: " + "; ".join(r["bad_lyrics"][:3])))
    if r.get("sr") != target_fs:
        p.append(("aviso", f"sample rate {r['sr']} Hz (o treino usa {target_fs} Hz – vai ser reamostrado)"))
    if r.get("channels", 1) > 1:
        p.append(("aviso", f"{r['channels']} canais (vai ser misturado para mono)"))
    if r.get("clip_pct", 0) > 0.05:
        p.append(("erro", f"clipping em {r['clip_pct']:.3f}% das amostras – regrave ou reduza o volume"))
    if abs(r.get("dc", 0.0)) > 0.01:
        p.append(("aviso", f"offset DC {r['dc']:+.4f} – vai ser removido"))
    if r.get("peak_dbfs", -99) < -30:
        p.append(("erro", f"pico muito baixo ({r['peak_dbfs']:.1f} dBFS) – áudio quase silencioso"))
    if r.get("silence_pct", 0) > max_silence_pct:
        p.append(("aviso", f"{r['silence_pct']:.0f}% do tempo em silêncio (< -60 dBFS)"))
    if r.get("spread_db", 99) < min_spread_db and r.get("notes", 0) > 4:
        p.append(("aviso", f"dinâmica muito plana ({r['spread_db']:.1f} dB entre P10 e P90) – sem variação de volume"))
    sd, ed = r.get("score_dur_s"), r.get("expect_s")
    dd = r.get("dur_delta_pct", 0)
    if sd:
        if r["dur_s"] < 0.85 * sd:
            p.append(("erro", f"áudio ({r['dur_s']:.1f}s) mais curto que a partitura ({sd:.1f}s) – estão desalinhados"))
        elif abs(dd) > 25:
            p.append(("aviso", f"áudio {r['dur_s']:.1f}s vs esperado {ed:.1f}s ({dd:+.0f}%) – confirme o lead-in/tail"))
    if r.get("phones", 0) < 30:
        p.append(("aviso", f"só {r.get('phones', 0)} fonemas – pouco para treinar"))
    return p


# ------------------------------------------------------------------ relatório
def run(folder: str, target_fs=48000, lead_sec=0.3, tail_sec=0.4, verbose=True) -> list:
    """Avalia todos os pares da pasta. Devolve lista de linhas (+ 'issues')."""
    pairs = find_pairs(folder)
    if not pairs:
        raise SystemExit("nenhum par wav+partitura (.json/.ust) em " + folder)
    rows = []
    for w, s in pairs:
        r = analyse_pair(w, s, lead_sec, tail_sec, target_fs)
        r["issues"] = problems(r, target_fs)
        r["n_err"] = sum(1 for lv, _ in r["issues"] if lv == "erro")
        r["n_warn"] = sum(1 for lv, _ in r["issues"] if lv == "aviso")
        rows.append(r)
        if verbose:
            flag = "ERRO " if r["n_err"] else ("aviso" if r["n_warn"] else "  ok ")
            print(f"  [{flag}] {r['file']:<38} {r.get('dur_s', 0):7.2f}s  "
                  f"pico {r.get('peak_dbfs', float('nan')):6.1f}  clip {r.get('clip_pct', 0):.3f}%  "
                  f"sil {r.get('silence_pct', 0):4.0f}%  Δ{r.get('dur_delta_pct', 0):+6.1f}%")
            for lv, msg in r["issues"]:
                print(f"          {lv}: {msg}")
    return rows


def summary(rows: list) -> str:
    n = len(rows)
    ne = sum(1 for r in rows if r["n_err"])
    nw = sum(1 for r in rows if not r["n_err"] and r["n_warn"])
    tot = sum(r.get("dur_s", 0) for r in rows)
    good = [r for r in rows if not r["n_err"]]
    sr = {}
    for r in rows:
        sr[r.get("sr", "?")] = sr.get(r.get("sr", "?"), 0) + 1
    lines = [
        f"pares: {n}   sem erros: {n - ne}   com erros: {ne}   só avisos: {nw}",
        f"duração total: {tot / 60:.1f} min   (recomendado ≥ 30 min para treino do zero)",
        f"sample rates: {sr}",
        f"aproveitáveis sem erros: {sum(r.get('dur_s', 0) for r in good) / 60:.1f} min",
    ]
    return "\n".join(lines)


# ------------------------------------------------------------------ limpeza
def clean(folder: str, outdir: str, target_fs=48000, remove_dc=True) -> list:
    """Escreve versões limpas (mono, sample rate alvo, sem DC) em `outdir`.

    Não corta silêncio nem normaliza por ficheiro: o tempo tem de bater com a
    partitura e a loudness relativa entre frases é informação do cantor.
    """
    os.makedirs(outdir, exist_ok=True)
    done = []
    for w, s in find_pairs(folder):
        sr, y = read_wav(w)
        if y.ndim > 1:
            y = y.mean(1)
        if remove_dc:
            y = y - y.mean()
        if sr != target_fs:
            g = math.gcd(int(sr), target_fs)
            y = resample_poly(y, target_fs // g, int(sr) // g)
            sr = target_fs
        peak = float(np.abs(y).max())
        if peak > 1.0:                       # só clip real, sem reescalonar o resto
            y = y / peak
        name = os.path.basename(w)
        wavfile.write(os.path.join(outdir, name), sr, (y * 32767).astype(np.int16))
        # partitura ao lado, para o par continuar válido
        import shutil
        shutil.copy2(s, os.path.join(outdir, os.path.basename(s)))
        done.append(name)
    return done
