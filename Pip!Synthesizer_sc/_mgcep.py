# -*- coding: utf-8 -*-
"""Round-trip: envolvente -> mgc -> envolvente.  Actual (least-squares) vs pysptk.mgcep."""
import sys, time
import numpy as np
sys.path.insert(0, r'C:\Users\35196\Documents\GitHub\Pip!Synthesizer_sc\vendor')
from tsdevkit import vocoder as V

FS, NFFT, NMGC, ALPHA = 48000, 2048, 50, 0.55
rng = np.random.default_rng(0)

# --- espetro de teste: envolvente suave + harmónicos (como cheaptrick) -------------
def make_frames(n=400):
    T = np.arange(2048)
    out = []
    for i in range(n):
        f0 = rng.uniform(80, 500)
        # envolvente de vocalidade: forma com formantes
        form = rng.uniform(300, 3500, 3)
        bw = rng.uniform(80, 300, 3)
        amp = 10 ** rng.uniform(-1.5, 0.0, 3)
        f = np.arange(NFFT // 2 + 1) * FS / NFFT
        env = np.log(np.maximum(1e-4, 0.02 + sum(a / (1 + ((f - fc) / b) ** 2) for a, fc, b in zip(amp, form, bw))))
        # harmónicos
        h = np.zeros_like(f)
        k = 1
        while k * f0 < FS / 2:
            h += (1.0 / k ** rng.uniform(0.7, 1.3)) * np.exp(-0.5 * ((f - k * f0) / (f0 * 0.35)) ** 2)
            k += 1
        sp = env + np.log(np.maximum(1e-6, h + 1e-3) * rng.uniform(0.5, 1.5))
        out.append(sp)
    return np.array(out)

frames = make_frames()[None].repeat(1, 0) if False else make_frames()
frames = np.asarray(frames)
print(f"{len(frames)} frames de teste")

def err(recon, ref):
    return float(np.mean((recon - ref) ** 2)), float(np.mean(np.abs(recon - ref)))

def mgc_of(lm):
    return lm[None, :]          # logmag_to_mgc/mgc_to_logmag esperam (T, nbins)

# --- A: actual --------------------------------------------------------------------
t0 = time.time()
mgcA = np.concatenate([V.logmag_to_mgc(mgc_of(lm), NMGC, ALPHA) for lm in frames], 0)
tA = time.time() - t0
reA = V.mgc_to_logmag(mgcA, ALPHA, NFFT)

# --- B: pysptk --------------------------------------------------------------------
import pysptk
print("pysptk", pysptk.__version__)
t0 = time.time()
mgcB = np.concatenate([pysptk.mgcep(lm, order=NMGC, alpha=ALPHA, gamma=0.0, itype=2)[None, :] for lm in frames], 0)
tB = time.time() - t0
reB = V.mgc_to_logmag(mgcB, ALPHA, NFFT)

for tag, rec in (("actual  logmag_to_mgc", reA), ("pysptk  mgcep", reB)):
    mse, mae = err(rec, frames)
    print(f"  {tag:<24} MSE {mse:.4f}  MAE {mae:.4f}  [{tA if rec is reA else tB:.1f}s]")

# também: potência do erro por banda de frequência
f = np.arange(NFFT // 2 + 1) * FS / NFFT
for tag, rec in (("actual", reA), ("pysptk", reB)):
    d = np.abs(rec - frames)
    print(f"  {tag:<8} por banda: <1kHz {d[:, f<1000].mean():.3f}  1-4k {d[(f>=1000)&(f<4000)].mean():.3f}  >4k {d[:, f>=4000].mean():.3f}")
