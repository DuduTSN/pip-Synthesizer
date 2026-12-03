@echo off
chcp 65001 >nul
REM Instala o suporte NNSVS/ENUNU (opcional).
REM Design: leve, sem instalar Visual Studio automaticamente, sem forçar vocoders.
REM Se ja estiver tudo, sai em silencio (ok para o iniciar.bat chamar sempre).

python -c "import torch, nnsvs.svs, nnmnkwii, pysptk, pyworld, utaupy, hydra, omegaconf, librosa, pyloudnorm, sklearn, h5py, joblib, parallel_wavegan" >nul 2>nul
if not errorlevel 1 goto optional_vocoders

echo.
echo ================================================================
echo  Suporte NNSVS / ENUNU (opcional)
echo  So e preciso se for usar cantores NNSVS/ENUNU.
echo  Pode demorar alguns minutos na primeira vez.
echo ================================================================
echo.

REM ---- PyTorch CPU (mais leve; GPU e opcional) ----
python -c "import torch" >nul 2>nul
if errorlevel 1 (
    echo [1/4] A instalar PyTorch ^(CPU^)...
    python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
    if errorlevel 1 (
        echo [AVISO] Falhou o indice CPU; a tentar o indice padrao...
        python -m pip install torch torchaudio
        if errorlevel 1 goto fail
    )
) else (
    echo [1/4] PyTorch ja instalado.
)

REM ---- Pacotes Python puros / com wheel ----
echo [2/4] A instalar dependencias Python...
python -m pip install "setuptools<81" wheel cython packaging tqdm einops ^
    hydra-core omegaconf hydra_colorlog librosa pyloudnorm tensorboard utaupy ^
    scikit-learn h5py joblib pyworld matplotlib kaldiio typeguard filelock pyyaml tensorboardX
if errorlevel 1 goto fail

REM ---- pysptk / nnmnkwii: preferir wheel; sem Build Tools automatico ----
echo [3/4] A instalar pysptk / nnmnkwii...
python -m pip install --only-binary :all: pysptk nnmnkwii >nul 2>nul
python -c "import pysptk, nnmnkwii" >nul 2>nul
if errorlevel 1 (
    python -c "import pysptk, nnmnkwii" >nul 2>nul
    if errorlevel 1 (
        call :havecl
        if errorlevel 1 (
            echo.
            echo [AVISO] pysptk/nnmnkwii precisam de compilacao e nao ha wheel disponivel.
            echo         Instale as Build Tools C++ manualmente ^(uma vez^):
            echo           https://visualstudio.microsoft.com/visual-cpp-build-tools/
            echo         Marque "Desenvolvimento para ambiente de trabalho com C++".
            echo         Depois volte a correr este script: instalar_nnsvs.bat
            echo.
            echo O programa continua a funcionar sem NNSVS ^(UTAU / DiffSinger / WORLD^).
            exit /b 0
        )
        echo A compilar pysptk / nnmnkwii ^(tem compilador C++^)...
        python -m pip install pysptk nnmnkwii
        if errorlevel 1 goto fail
    )
)

REM ---- nnsvs + parallel_wavegan (sem pysinsy) ----
echo [4/4] A instalar nnsvs e parallel_wavegan...
python -m pip install parallel_wavegan --no-deps --no-build-isolation
if errorlevel 1 goto fail
python -m pip install nnsvs --no-deps
if errorlevel 1 goto fail

python -c "import torch, nnsvs.svs, nnmnkwii, pysptk, pyworld, utaupy, hydra, omegaconf, librosa, pyloudnorm, sklearn, h5py, joblib, parallel_wavegan" >nul 2>nul
if errorlevel 1 goto fail
echo NNSVS base instalado com sucesso.

:optional_vocoders
REM Vocoders opcionais: so se torch existir e o modulo faltar (modelos ENUNU recentes).
python -c "import torch" >nul 2>nul
if errorlevel 1 exit /b 0

REM Wavehax (silencioso se ja estiver)
python -c "import wavehax.generators" >nul 2>nul
if not errorlevel 1 goto skipwave
echo A instalar vocoder Wavehax ^(opcional^)...
python -m pip install einops >nul 2>nul
python -m pip install "https://github.com/chomeyama/wavehax/archive/HEAD.zip" --no-deps >nul 2>nul
python -c "import wavehax.generators" >nul 2>nul
if not errorlevel 1 goto skipwave
for /f "delims=" %%S in ('python -c "import site;print(site.getusersitepackages())"') do set "USP=%%S"
set "WTMP=%TEMP%\wavehax_dl"
rmdir /s /q "%WTMP%" >nul 2>nul
mkdir "%WTMP%"
curl -L -o "%WTMP%\w.zip" "https://github.com/chomeyama/wavehax/archive/HEAD.zip" >nul 2>nul
powershell -NoProfile -Command "Expand-Archive -Force '%WTMP%\w.zip' '%WTMP%'" >nul 2>nul
if not exist "%USP%" mkdir "%USP%"
for /d %%D in ("%WTMP%\wavehax-*") do xcopy /e /i /y "%%D\wavehax" "%USP%\wavehax" >nul
python -c "import wavehax.generators" >nul 2>nul
if errorlevel 1 echo [AVISO] Wavehax nao instalado; so alguns modelos ENUNU recentes precisam dele.
:skipwave

REM uSFGAN
python -c "import usfgan.models" >nul 2>nul
if not errorlevel 1 goto skipusf
echo A instalar vocoder uSFGAN ^(opcional^)...
python -m pip install "https://github.com/nnsvs/HN-UnifiedSourceFilterGAN/archive/HEAD.zip" --no-deps --no-build-isolation >nul 2>nul
python -c "import usfgan.models" >nul 2>nul
if not errorlevel 1 goto skipusf
for /f "delims=" %%S in ('python -c "import site;print(site.getusersitepackages())"') do set "USP=%%S"
set "UTMP=%TEMP%\usfgan_dl"
rmdir /s /q "%UTMP%" >nul 2>nul
mkdir "%UTMP%"
curl -L -o "%UTMP%\u.zip" "https://github.com/nnsvs/HN-UnifiedSourceFilterGAN/archive/HEAD.zip" >nul 2>nul
powershell -NoProfile -Command "Expand-Archive -Force '%UTMP%\u.zip' '%UTMP%'" >nul 2>nul
if not exist "%USP%" mkdir "%USP%"
for /d %%D in ("%UTMP%\HN-UnifiedSourceFilterGAN-*") do xcopy /e /i /y "%%D\usfgan" "%USP%\usfgan" >nul
python -c "import usfgan.models" >nul 2>nul
if errorlevel 1 echo [AVISO] uSFGAN nao instalado; so alguns modelos ENUNU precisam dele.
:skipusf

REM fork nnsvs com Wavehax, se o do PyPI nao tiver
python -c "import nnsvs.svs,inspect,sys;sys.exit(0 if 'wavehax' in inspect.getsource(nnsvs.svs).lower() else 1)" >nul 2>nul
if not errorlevel 1 exit /b 0
python -c "import wavehax.generators" >nul 2>nul
if errorlevel 1 exit /b 0
echo A atualizar nnsvs para o fork com Wavehax...
python -m pip install "https://github.com/taroushirani/nnsvs/archive/refs/heads/wavehax-support.zip" --no-deps --force-reinstall >nul 2>nul
exit /b 0

:havecl
set "VSW=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSW%" exit /b 1
"%VSW%" -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | findstr /r "." >nul
exit /b %errorlevel%

:fail
echo.
echo [ERRO] Falhou a instalacao do suporte NNSVS.
echo O programa continua a funcionar sem NNSVS ^(UTAU, DiffSinger, WORLD^).
echo Para tentar de novo:  instalar_nnsvs.bat
exit /b 1
