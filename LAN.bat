@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto failed
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import PySide6.QtWidgets" >nul 2>&1
if errorlevel 1 (
    "%PY%" -m pip install -r tools\requirements.txt
    if errorlevel 1 goto failed
)
"%PY%" tools\launcher.py
if not errorlevel 1 exit /b 0
:failed
echo Check Python 3.12 x64 and your internet connection.
pause
exit /b 1
