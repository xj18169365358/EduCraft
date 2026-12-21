@echo off
setlocal
cd /d "%~dp0"
py -3.13 --version >nul 2>nul
if %errorlevel% equ 0 (
    py -3.13 scripts\start.py %*
) else (
    python scripts\start.py %*
)
set "START_RESULT=%errorlevel%"
if not "%START_RESULT%"=="0" pause
exit /b %START_RESULT%
