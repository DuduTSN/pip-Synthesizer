"""Diagnóstico de um voicebank DiffSinger: vocoder pedido/usado, entradas dos modelos e uma síntese de teste
(vogal «a», 220 Hz) com estatísticas do mel e do áudio, para comparar voicebanks que soam bem e mal.
Uso: python tools/diagnose_diffsinger.py "pasta_do_voicebank"
Grava também <nome do voicebank>_teste.wav na pasta atual."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from core import diffsinger as ds  # noqa: E402
from scipy.io import wavfile  # noqa: E402


def show(title, text):
    print(f"\n--- {title}")
    print(text)


b = ds.DiffSingerBank(sys.argv[1])
print("voicebank        :", b.name)
print("vocoder pedido   :", b.cfg.get("vocoder") or "(nenhum; usa nsf_hifigan)")
print("vocoder usado    :", b.voc_dir or "NÃO ENCONTRADO")
print("sample_rate / hop:", b.sr, "/", b.hop)
if getattr(b, "voc_note", ""):
    print("AVISO            :", b.voc_note)
print("língua           :", b.lang, "| speakers:", list(b.speakers) or "-")

keys = {k: v for k, v in b.cfg.items() if not isinstance(v, (list, dict)) or len(str(v)) < 120}
show("dsconfig.yaml (resumo)", "\n".join(f"{k}: {v}" for k, v in keys.items()))
for fn in ("vocoder.yaml", "config.json"):
    p = os.path.join(b.voc_dir or "", fn)
    if os.path.isfile(p):
        show(fn, open(p, encoding="utf-8", errors="replace").read()[:1500])

# letras de teste: python tools/diagnose_diffsinger.py pasta "hello" "か" -> fonemas e o que conta como consoante/vogal
for lyric in sys.argv[2:]:
    r = b.phonemize(lyric)
    if isinstance(r, list):
        print(f"letra «{lyric}»: " + " ".join(f"{x}({'C' if b.is_cons(x) else 'V'})" for x in r))
    else:
        print(f"letra «{lyric}»:", r)

ac, voc = b.acoustic(), b.vocoder()
show("acoustic entradas", "\n".join(f"{i.name} {i.type} {i.shape}" for i in ac.get_inputs()))
show("acoustic saídas", "\n".join(f"{o.name} {o.type} {o.shape}" for o in ac.get_outputs()))
show("vocoder entradas", "\n".join(f"{i.name} {i.type} {i.shape}" for i in voc.get_inputs()))
show("vocoder saídas", "\n".join(f"{o.name} {o.type} {o.shape}" for o in voc.get_outputs()))
print("vocoder ficheiro :", b._vocoder_path())

# modelos de variância (dsdur / dspitch / dsvariance): mostra as entradas e saídas para conferir os nomes
print("\nvariância        :", b.var.kinds() or "nenhum modelo (dsdur/dspitch/dsvariance)")
for k in b.var.kinds():
    st = b.var.stages[k]
    for label, getter in (("linguistic", st.lin), (st.mkey, st.net)):
        try:
            se = getter()
            show(f"variância/{k}: {label} entradas", "\n".join(f"{i.name} {i.type} {i.shape}" for i in se.get_inputs()))
            show(f"variância/{k}: {label} saídas", "\n".join(f"{o.name} {o.type} {o.shape}" for o in se.get_outputs()))
        except Exception as ex:  # noqa: BLE001
            print(f"  variância/{k}: {label}: ERRO {ex}")

# síntese de teste: SP a SP, 220 Hz
sp, a = b.resolve("SP"), b.resolve("a")
if not (sp and a):
    sys.exit("\n(sem símbolos SP/a para o teste)")
ft = b.hop / b.sr
durs = [int(0.1 / ft), int(1.0 / ft), int(0.1 / ft)]
T = sum(durs)
f0 = np.full(T, 220.0, dtype=np.float32)
toks = [b.ids[sp], b.ids[a], b.ids[sp]]
opts = {"ds_steps": 20, "ds_speedup": 10, "ds_speaker": ""}
mel = ac.run(None, ds._acoustic_feed(b, ac, toks, durs, f0, opts))[0]
print(f"\nmel: forma {mel.shape}  min {mel.min():.2f}  max {mel.max():.2f}  média {mel.mean():.2f}")
mid = mel[0, durs[0] + 10: durs[0] + durs[1] - 10]
print(f"mel (só a vogal): min {mid.min():.2f}  max {mid.max():.2f}  média {mid.mean():.2f}")
print("mel por banda (média, 0 a 127, de 16 em 16):", np.round(mid.mean(0)[::16], 2).tolist())
print("mel_base detetada:", ds.mel_base_of(b, mel, opts), "| vocoder espera ln:", b.voc_ln, "| conversão aplicada:",
      b.voc_ln and ds.mel_base_of(b, mel, opts) == "10")
wave = ds._infer(b, toks, durs, f0, opts)
print(f"áudio: {len(wave)} amostras  pico {np.abs(wave).max():.3f}  rms {np.sqrt((wave ** 2).mean()):.3f}")
out = f"{b.name}_teste.wav".replace(" ", "_")
wavfile.write(out, ds.SR, wave.astype(np.float32))
print("gravado:", os.path.abspath(out))
