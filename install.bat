@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === KaraokeMaker installer ===

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Install Python 3.10+ from python.org, tick "Add to PATH".
  pause
  exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python 3.10+ required.
  pause
  exit /b 1
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo [WARN] ffmpeg not found. Installing via winget...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
)

where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo No NVIDIA GPU - installing CPU torch...
  pip install torch
) else (
  echo NVIDIA GPU detected - installing CUDA torch...
  pip install torch --index-url https://download.pytorch.org/whl/cu128
)

pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] pip install failed.
  pause
  exit /b 1
)

echo === Done. Now run run.bat ===
pause