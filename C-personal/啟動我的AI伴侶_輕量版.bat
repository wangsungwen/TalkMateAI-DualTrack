@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_personal.ps1" -Mode tunnel -Lite
echo.
pause
