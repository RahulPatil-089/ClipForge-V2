@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo ClipForge requires the local virtual environment. & exit /b 1)
set "TEMP=%~dp0data\temp"
set "TMP=%TEMP%"
set "TMPDIR=%TEMP%"
set "PIP_CACHE_DIR=%~dp0cache\pip"
set "npm_config_cache=%~dp0cache\npm"
set "HF_HOME=%~dp0cache\huggingface"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
.venv\Scripts\python.exe -B backend\stop.py
