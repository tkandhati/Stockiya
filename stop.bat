@echo off
setlocal
cd /d "%~dp0"

echo.
echo ================================================================
echo   Stockiya  --  stopping
echo ================================================================
echo.

set killed=0

REM ---- Kill middleware (port 8000) --------------------------------
echo Looking for middleware on port 8000...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do (
    echo   Stopping middleware ^(PID %%a^)
    taskkill /F /T /PID %%a >nul 2>&1
    set killed=1
)

REM ---- Kill frontend (Vite — 5173, plus fallback 5174-5176) -------
for %%p in (5173 5174 5175 5176) do (
    for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%%p " ^| findstr "LISTENING"') do (
        echo   Stopping frontend on port %%p ^(PID %%a^)
        taskkill /F /T /PID %%a >nul 2>&1
        set killed=1
    )
)

REM ---- Close spawned launcher console windows cleanly -------------
taskkill /F /T /FI "WINDOWTITLE eq Stockiya middleware*" >nul 2>&1
taskkill /F /T /FI "WINDOWTITLE eq Stockiya frontend*" >nul 2>&1

echo.
if %killed%==0 (
    echo Nothing was running. Stockiya was already stopped.
) else (
    echo Stockiya stopped cleanly.
)
echo.
timeout /t 2 /nobreak >nul
exit /b 0
