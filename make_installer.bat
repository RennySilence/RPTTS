@echo off
rem RPTTS: builds the installer into installer_output (see make_installer.ps1)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0make_installer.ps1"
pause
