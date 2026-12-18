@echo off
chcp 65001 >nul
cd /d "%~dp0"
where git >nul 2>nul
if not errorlevel 1 git pull
call install.bat
pause