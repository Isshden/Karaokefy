@echo off
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
  echo [x] git not found - code will not update. Install git, or unzip the repo over this folder.
  goto install
)
git rev-parse --is-inside-work-tree >nul 2>nul
if errorlevel 1 (
  echo [x] this folder is not a git repo - code will not update.
  echo     Re-clone the repo, or unzip it over this folder.
  goto install
)
git pull
:install
call install.bat
pause