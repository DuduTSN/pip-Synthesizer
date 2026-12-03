@echo off
chcp 65001 >nul
REM Instala o pyworld (motor WORLD). Chamado pelo iniciar.bat e pelo build_exe.bat.
REM O pyworld e opcional: sem ele o programa funciona e so os motores WORLD ficam desativados.
REM Uso:  instalar_world.bat [force]   (force = tenta outra vez mesmo que ja tenha falhado antes)
python -c "import pyworld" >nul 2>nul
if not errorlevel 1 exit /b 0

REM Se ja falhou antes, nao repete (evita voltar a pedir o compilador em todas as aberturas)
set "MARK=%USERPROFILE%\.pip_synth\world_falhou.txt"
if /i not "%~1"=="force" if exist "%MARK%" (
    echo [AVISO] Motor WORLD desativado: a instalacao do pyworld falhou antes. Para tentar de novo: instalar_world.bat force
    exit /b 1
)

echo A instalar o pyworld ^(motor WORLD, so na primeira vez^)...
REM 1) versao ja compilada (rapido, sem compilador)
python -m pip install --only-binary :all: pyworld >nul 2>nul
python -c "import pyworld" >nul 2>nul
if not errorlevel 1 goto ok

REM 2) sem versao pronta para este Python: compila (precisa do compilador C++ da Microsoft)
call :havecl
if errorlevel 1 (
    echo.
    echo ================================================================
    echo O pyworld nao tem versao pronta para este Python e precisa do compilador
    echo C++ da Microsoft ^(Visual Studio Build Tools^). A instalar...
    echo Aceite o pedido de administrador e ESPERE ate terminar ^(varios GB^).
    echo ================================================================
    where winget >nul 2>nul
    if errorlevel 1 goto manual
    winget install --id Microsoft.VisualStudio.2022.BuildTools -e --accept-package-agreements --accept-source-agreements --override "--passive --norestart --wait --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 --add Microsoft.VisualStudio.Component.Windows11SDK.22621"
    call :havecl
    if errorlevel 1 goto manual
)
echo A compilar o pyworld...
python -m pip install pyworld
python -c "import pyworld" >nul 2>nul
if not errorlevel 1 goto ok
python -m pip install cython setuptools wheel numpy
python -m pip install pyworld --no-build-isolation
python -c "import pyworld" >nul 2>nul
if errorlevel 1 goto fail

:ok
if exist "%MARK%" del "%MARK%" >nul 2>nul
exit /b 0

:havecl
set "VSW=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSW%" exit /b 1
"%VSW%" -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | findstr /r "." >nul
exit /b %errorlevel%

:manual
echo.
echo Nao foi possivel instalar o compilador automaticamente. Instale a mao:
echo   1. https://visualstudio.microsoft.com/visual-cpp-build-tools/
echo   2. Marque "Desenvolvimento para ambiente de trabalho com C++" ^(inclui MSVC e Windows SDK^)
echo   3. Depois de terminar, execute:  instalar_world.bat force
:fail
echo.
echo [ERRO] Falhou a instalacao do pyworld. O programa continua a funcionar sem o motor WORLD
echo ^(os motores PSOLA e o resampler externo nao precisam dele^).
if not exist "%USERPROFILE%\.pip_synth" mkdir "%USERPROFILE%\.pip_synth" >nul 2>nul
echo falhou> "%MARK%"
pause
exit /b 1
