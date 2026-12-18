# -*- coding: utf-8 -*-
"""Comparação de análise mel-cepstral sobre envelope real (WORLD cheaptrick).

Convenção do devkit:  ln|H(w)| = sum_k c_k cos(k*beta(w))   (vocoder.mgc_to_logmag)
"""
import sys, os, time, glob, warnings
warnings.filterwarnings("ignore")
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
from tsdevkit import vocoder as V

FS, NMGC, ALPHA, FP, NFFT = 48000, 50, 0.55, 240, 2048

wav = glob.glob(os.path.join(HERE, "dist", "pip_synth", "_internal", "pysptk", "example_audio_data", "*.wav"))[0]
from scipy.io import wavfile
from math import gcd
from scipy.signal import resample_poly
sr, x = wavfile.read(wav)
x = x.astype(np.float64) / (np.iinfo(x.dtype).max if x.dtype.kind == "i" else 128)
if x.ndim > 1:
    x = x.mean(1)
if sr != FS:
    g = gcd(sr, FS); x = resample_poly(x, FS // g, sr // g)
x = x[:FS * 8]

import pyworld as pw
f0, t = pw.harvest(x, FS, frame_period=1000 * FP / FS)
f0 = pw.stonemask(x, f0, t, FS)
sp = pw.cheaptrick(x, f0, t, FS)                 # potência
sp = V._resample_bins(sp, NFFT // 2 + 1)
lm = 0.5 * np.log(np.maximum(sp, 1e-12))         # ln|H|
print(f"{len(lm)} frames  |  ln|H| min {lm.min():.1f} max {lm.max():.1f}")

import pysptk
res = {}

# A: actual
t0 = time.time(); res["A actual logmag_to_mgc"] = (V.logmag_to_mgc(lm, NMGC, ALPHA), time.time() - t0)

# B: pysptk.sp2mc (potencia -> mc)
try:
    t0 = time.time()
    mc = np.stack([pysptk.sp2mc(s, NMGC, ALPHA) for s in sp])
    res["B pysptk.sp2mc"] = (mc, time.time() - t0)
except Exception as e:
    print("sp2mc falhou:", e)

# B2: pysptk.mcep itype=2 (log amplitude)
try:
    t0 = time.time()
    mc = np.stack([pysptk.mcep(r, order=NMGC, alpha=ALPHA, itype=2) for r in lm])
    res["B2 pysptk.mcep(itype=2)"] = (mc, time.time() - t0)
except Exception as e:
    print("mcep falhou:", str(e)[:80])

# B3: pysptk.mcep itype=3 (amplitude)
try:
    t0 = time.time()
    mc = np.stack([pysptk.mcep(np.exp(r), order=NMGC, alpha=ALPHA, itype=3) for r in lm])
    res["B3 pysptk.mcep(itype=3)"] = (mc, time.time() - t0)
except Exception as e:
    print("mcep(3) falhou:", str(e)[:80])

# C: pysptk.mgcep com min_det pequeno
for md in (1e-6,):
    pass

print(f"\n{'método':<34}{'MSE':>9}{'MAE':>9}{'tempo':>9}{'c0':>9}")
for k, (mc, tt) in res.items():
    re = V.mgc_to_logmag(mc, ALPHA, NFFT)
    d = re - lm
    print(f"{k:<34}{np.mean(d**2):>9.4f}{np.mean(np.abs(d)):>9.4f}{tt:>8.2f}s{mc[:,0].mean():>9.2f}")

# ajuste afim (c0 e escala) para ver se a diferença é só convenção
if len(res) > 1:
    for k in list(res)[1:]:
        mc = res[k][0]
        re = V.mgc_to_logmag(mc, ALPHA, NFFT)
        a = np.cov(re.ravel(), lm.ravel())[0, 1] / np.var(re.ravel())
        b = lm.mean() - a * re.mean()
        d = a * re + b - lm
        print(f"  {k:<32} afim a={a:.3f} b={b:+.3f} -> MSE {np.mean(d**2):.4f} MAE {np.mean(np.abs(d)):.4f}")
    a = np.cov(res[list(res)[0]][0].ravel(), res[list(res)[1]][0].ravel())
    mcA, mcB = res[list(res)[0]][0], res[list(res)[1]][0]
    print(f"\nc0  A {mcA[:,0].mean():+.3f}  B {mcB[:,0].mean():+.3f}   mediana(A-B) {np.median(mcA[:,0]-mcB[:,0]):+.3f}")
    print(f"c1..c49 |A| médio {np.abs(mcA[:,1:]).mean():.4f}   |B| {np.abs(mcB[:,1:]).mean():.4f}")
