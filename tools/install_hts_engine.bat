@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

if not exist "%USERPROFILE%\.local\bin" mkdir "%USERPROFILE%\.local\bin"

REM Ja existe no PATH do utilizador?
if exist "%USERPROFILE%\.local\bin\hts_engine.exe" (
    endlocal
    exit /b 0
)

REM Existe em bin\ ao lado do programa?
if exist "%~dp0..\bin\hts_engine.exe" (
    copy /Y "%~dp0..\bin\hts_engine.exe" "%USERPROFILE%\.local\bin\" >nul 2>nul
    endlocal
    exit /b 0
)

REM Linux binary no pack (nao serve no Windows, mas evita ruido)
if exist "%~dp0..\bin\hts_engine.linux" (
    endlocal
    exit /b 0
)

echo [AVISO] hts_engine.exe nao encontrado - sintese HTS classica indisponivel por agora.
echo         Coloca hts_engine.exe em bin\ ou em %%USERPROFILE%%\.local\bin\
endlocal
exit /b 0
