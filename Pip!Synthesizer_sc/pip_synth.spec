# -*- mode: python ; coding: utf-8 -*-
# Uso:  python -m PyInstaller pip_synth.spec --noconfirm --clean
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

sys.path.insert(0, os.path.abspath("vendor"))   # para o collect_submodules("tsdevkit") achar o pacote

datas, binaries, hiddenimports = [], [], []
for pkg in ("soundfile", "cryptography", "onnxruntime", "onnx", "yaml",
            "torch", "nnsvs", "nnmnkwii", "utaupy", "hydra", "omegaconf",   # NNSVS / ENUNU
            "pysptk", "pyworld",
            # importados pelo nnsvs.svs em runtime (sem eles o exe rebenta ao sintetizar)
            "librosa", "sklearn", "h5py", "joblib", "pyloudnorm", "tqdm",
            "parallel_wavegan", "setuptools",   # setuptools = pkg_resources (nnmnkwii)
            "Cython",
            # vocoders: wavehax (load_vocoder faz `from wavehax.modules import …` e o
            # hydra _target_ do gerador é «wavehax.generators.*» por string) e usfgan;
            # torchaudio é obrigatório (wavehax.modules.periodic / usfgan.models)
            "wavehax", "usfgan", "torchaudio", "einops"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hiddenimports += h
    except Exception as e:  # pacote em falta: avisa mas continua
        print(f"AVISO: não foi possível recolher {pkg}: {e}")

datas += [("ui/assets", "ui/assets")]          # logótipos e ícone da interface

# TSVoiceDevKit (desencriptar .tsvoice / empacotar .chrvoice)
if os.path.isdir("vendor/tsvoice_devkit"):
    datas += [("vendor/tsvoice_devkit", "vendor/tsvoice_devkit")]

# TSDevKit (aba SVSS: info, converter, síntese, treino, fine-tuning) + voicebank f831 incluído
if os.path.isdir("vendor/tsdevkit"):
    datas += [("vendor/tsdevkit", "vendor/tsdevkit")]
if os.path.isdir("vendor/voices"):
    datas += [("vendor/voices", "vendor/voices")]

# resampler externo incluído (pasta «resampler» ao lado do programa)
if os.path.exists("resampler/resampler.exe"):
    datas += [("resampler/resampler.exe", "resampler")]

# hts_engine se existir ao lado
if os.path.exists("bin/hts_engine.exe"):
    binaries += [("bin/hts_engine.exe", "bin")]
elif os.path.exists("bin/hts_engine"):
    binaries += [("bin/hts_engine", "bin")]

try:   # o hydra.instantiate carrega as classes do nnsvs pelo nome
    hiddenimports += collect_submodules("nnsvs") + collect_submodules("hydra")
except Exception as e:
    print(f"AVISO: submódulos nnsvs/hydra: {e}")

try:   # o TSDevKit é importado tarde (em vendor/), por isso lista-se aqui
    hiddenimports += collect_submodules("tsdevkit")
except Exception as e:
    print(f"AVISO: submódulos tsdevkit: {e}")

hiddenimports += [
    "core.svss_runner",
    "core.nnsvs_bank",
    "core.hts_bank",
    "tsvoice_devkit",
    "tsvoice_devkit.voice",
    "tsvoice_devkit.crypto",
    "tsvoice_devkit.convert",
    "tsvoice_devkit.chrvoice",
    'onnxruntime', 'yaml',
    "core.resamplers", "core.phonemizers", "core.synth", "core.engine", "core.library",
    "core.voicebank", "core.crypto", "core.diffsinger", "core.cache", "core.pitchcurve", "ui.background", "core.project", "core.settings", "core.i18n", "core.i18n_en",
    "core.ext", "ui.ext_tab",   # suplementos da pasta ext/
    "scipy.signal", "scipy.io.wavfile",
    "PySide6.QtMultimedia",
]

# Módulos Qt que o programa não usa (reduzem muito o tamanho)
# NOTA: tkinter NÃO pode estar excluído — usfgan/models/discriminator.py faz
# `from tkinter import W` no topo e é importado pelo hydra ao carregar um vocoder usfgan.
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.QtQuickWidgets", "PySide6.QtDesigner", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtBluetooth",
    "PySide6.QtNfc", "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtLocation",
    "PySide6.QtPositioning", "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSpatialAudio",
    "matplotlib", "IPython", "pytest",
]

icon = "icon.ico" if os.path.exists("icon.ico") else None

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="pip_synth",
    console=False,          # sem janela preta; erros vão para ~/.pip_synth/crash.log
    icon=icon,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="pip_synth", upx=False)
