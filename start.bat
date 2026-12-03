@echo off
cd /d "%~dp0"
rem RPTTS from source: setup_rvc.ps1 makes its own Python environment in .venv
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0RTTS.py"
    exit /b 0
)
where pyw >nul 2>&1
if not errorlevel 1 (
    start "" pyw "%~dp0RTTS.py"
    exit /b 0
)
where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw "%~dp0RTTS.py"
    exit /b 0
)
echo Python was not found. Run setup_rvc.ps1 first (see README.md, "Build it yourself").
pause
