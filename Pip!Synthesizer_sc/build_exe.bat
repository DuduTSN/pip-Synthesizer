@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title pip!Synthesizer - criar .exe

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado. Instale de https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/5] A instalar dependencias e PyInstaller...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo [ERRO] Falhou a instalacao das dependencias.
    pause
    exit /b 1
)

set "PYTHONPATH=%~dp0vendor;%PYTHONPATH%"
set "PATH=%USERPROFILE%\.local\bin;%~dp0bin;%PATH%"

call instalar_world.bat force
call instalar_nnsvs.bat
if exist "tools\install_hts_engine.bat" call tools\install_hts_engine.bat

echo [2/5] A gerar o icone...
python tools\make_icon.py

echo [3/5] A compilar...
python -m PyInstaller pip_synth.spec --noconfirm --clean
if errorlevel 1 (
    echo [ERRO] A compilacao falhou.
    pause
    exit /b 1
)

echo [4/5] A copiar vendor e binarios para dist...
rem O exe intermedio em build\ nao tem a pasta _internal ao lado (so existe em dist\):
rem apaga-se para ninguem o executar por engano e levar ao erro "Failed to load Python DLL".
if exist "build\pip_synth\pip_synth.exe" del /Q "build\pip_synth\pip_synth.exe"
if not exist "dist\pip_synth\vendor" mkdir "dist\pip_synth\vendor"
xcopy /E /I /Y "vendor\tsvoice_devkit" "dist\pip_synth\vendor\tsvoice_devkit\" >nul
xcopy /E /I /Y "vendor\tsdevkit" "dist\pip_synth\vendor\tsdevkit\" >nul
xcopy /E /I /Y "vendor\voices" "dist\pip_synth\vendor\voices\" >nul
if exist "voices\*.chrvoice" (
    if not exist "dist\pip_synth\voices" mkdir "dist\pip_synth\voices"
    copy /Y "voices\*.chrvoice" "dist\pip_synth\voices\" >nul
    if errorlevel 1 (
        echo [ERRO] Nao consegui copiar os voicebanks .chrvoice incluidos.
        pause
        exit /b 1
    )
)
if not exist "dist\pip_synth\tools" mkdir "dist\pip_synth\tools"
if exist "tools\install_hts_engine.bat" copy /Y "tools\install_hts_engine.bat" "dist\pip_synth\tools\" >nul
if exist "bin\hts_engine.exe" (
    if not exist "dist\pip_synth\bin" mkdir "dist\pip_synth\bin"
    copy /Y "bin\hts_engine.exe" "dist\pip_synth\bin\" >nul
)
if exist "%USERPROFILE%\.local\bin\hts_engine.exe" (
    if not exist "dist\pip_synth\bin" mkdir "dist\pip_synth\bin"
    copy /Y "%USERPROFILE%\.local\bin\hts_engine.exe" "dist\pip_synth\bin\" >nul
)

echo [4b/5] A criar a pasta dos suplementos (ext)...
rem A pasta ext/ fica AO LADO do pip_synth.exe, como o programa espera.
rem Os .pipsynth que estiverem em ext\ na raiz do projeto sao copiados para la.
python tools\make_ext_folder.py "dist\pip_synth\ext" "ext"
if errorlevel 1 (
    echo [ERRO] Nao consegui criar a pasta ext dos suplementos.
    pause
    exit /b 1
)

echo [5/5] Concluido.
echo.
echo Programa: %~dp0dist\pip_synth\pip_synth.exe
echo Distribui a pasta inteira dist\pip_synth ^(ou zip^).
echo.
pause
endlocal
