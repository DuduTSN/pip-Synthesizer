@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -c "import PySide6, numpy, scipy" >nul 2>nul
if errorlevel 1 python -m pip install numpy scipy PySide6
python hts_tool.py %*
if errorlevel 1 pause
