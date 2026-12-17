@echo off
setlocal
cd /d "%~dp0" || exit /b 1
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -B scripts\erp.py bind
) else (
    python -B scripts\erp.py bind
)
set "bind_result=%ERRORLEVEL%"
pause
exit /b %bind_result%
