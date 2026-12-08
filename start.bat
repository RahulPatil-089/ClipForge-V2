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
where ffmpeg >nul 2>&1 || (echo FFmpeg is required on PATH. & exit /b 1)
where ffprobe >nul 2>&1 || (echo FFprobe is required on PATH. & exit /b 1)
where node >nul 2>&1 || echo Node is unavailable. YouTube extraction may fail.
.venv\Scripts\python.exe -B -c "import faster_whisper, cv2, yt_dlp" || exit /b 1
echo http://127.0.0.1:8766
if /I "%~1"=="--headless" (
  .venv\Scripts\python.exe -B backend\app.py
) else (
  .venv\Scripts\python.exe -B backend\app.py --open
)
