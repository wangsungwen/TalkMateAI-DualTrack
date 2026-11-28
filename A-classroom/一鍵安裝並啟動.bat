@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_classroom.ps1" -Mode tunnel
echo.
pause
