@echo off
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
  echo [!] git не найден — код не обновится. Поставь git или распакуй zip репо поверх папки.
  goto install
)
git rev-parse --is-inside-work-tree >nul 2>nul
if errorlevel 1 (
  echo [!] Эта папка не git-репо — код не обновится.
  echo     Перекачай репо (git clone) или распакуй zip поверх папки.
  goto install
)
git pull
:install
call install.bat
pause