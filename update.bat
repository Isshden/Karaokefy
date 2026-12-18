@echo off
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>nul
if errorlevel 1 (
  echo [!] git не найден — код не обновится. Поставь git или распакуй zip репо поверх папки.
) else (
  git pull
)
call install.bat
pause