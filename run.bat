@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 call install.bat

python -c "import yt_dlp, demucs, faster_whisper, torch" >nul 2>nul
if errorlevel 1 call install.bat

if not exist out mkdir out
set PYTHONPATH=src
set PYTHONUTF8=1

start "" http://127.0.0.1:8765/
python -u -m karaoke --serve out --port 8765
pause