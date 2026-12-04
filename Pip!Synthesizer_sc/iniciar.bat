@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title pip!Synthesizer - iniciar

where python >nul 2>nul
if errorlevel 1 (
    echo Python nao encontrado. Instale o Python 3.11 ou 3.12 de https://www.python.org/downloads/
    echo ^(marque "Add python.exe to PATH" no instalador^).
    pause
    exit /b 1
)

python -c "import PySide6, numpy, scipy, soundfile, cryptography, onnxruntime, onnx, yaml" >nul 2>nul
if errorlevel 1 (
    echo A instalar dependencias ^(so na primeira vez^)...
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERRO] Falhou a instalacao das dependencias. Verifique a ligacao a internet.
        pause
        exit /b 1
    )
)

REM TSVoiceDevKit + TSDevKit (vendor local)
set "PYTHONPATH=%~dp0vendor;%PYTHONPATH%"

REM hts_engine opcional
if exist "tools\install_hts_engine.bat" call tools\install_hts_engine.bat
set "PATH=%USERPROFILE%\.local\bin;%~dp0bin;%PATH%"

call instalar_world.bat
call instalar_nnsvs.bat

where pythonw >nul 2>nul
if errorlevel 1 (
    python main.py
) else (
    start "" pythonw main.py
)
endlocal
