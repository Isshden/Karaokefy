@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PATH=%CD%\bin\ffmpeg\bin;%PATH%
set PY=%CD%\runtime\python.exe
if exist "%PY%" goto run
where python >nul 2>nul
if errorlevel 1 (
  call install.bat
  set PY=%CD%\runtime\python.exe
)
:run
if not exist out mkdir out
"%PY%" -c "import yt_dlp, demucs, faster_whisper, torch, PIL" >nul 2>nul
if errorlevel 1 (
  echo deps missing - installing...
  call install.bat
)
set PYTHONPATH=src
set PYTHONUTF8=1
set HF_HOME=%CD%\models\hf
start "" http://127.0.0.1:8765/
"%PY%" -u -m karaoke --serve out --port 8765
pause