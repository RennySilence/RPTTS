@echo off
rem Builds RPTTS.exe in this folder and runs its self-test (see build_exe.ps1).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_exe.ps1"
pause
