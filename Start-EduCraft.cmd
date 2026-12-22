@echo off
setlocal
cd /d "%~dp0"
if exist ".python\python.exe" (
    ".python\python.exe" scripts\start.py %*
) else (
    py -3.13 --version >nul 2>nul
    if errorlevel 1 (
        python scripts\start.py %*
    ) else (
        py -3.13 scripts\start.py %*
    )
)
set "START_RESULT=%errorlevel%"
if not "%START_RESULT%"=="0" pause
exit /b %START_RESULT%
