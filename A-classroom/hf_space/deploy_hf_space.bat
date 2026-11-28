@echo off
cd /d "%~dp0"
set PATH=%USERPROFILE%\.local\bin;%PATH%
where uv >nul 2>nul || powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
set PATH=%USERPROFILE%\.local\bin;%PATH%
set PYTHONIOENCODING=utf-8
uv run --no-project --python 3.10 --with huggingface_hub python deploy_hf_space.py
echo.
pause
