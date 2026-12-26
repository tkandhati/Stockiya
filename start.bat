@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo.
echo ================================================================
echo   Stockiya  --  one-click launch
echo ================================================================
echo.

REM ---- [1/4] Resolve Python runtime (prefer backend\.venv) --------
set "PY_CMD="
if exist "backend\.venv\Scripts\python.exe" (
    set "PY_CMD=backend\.venv\Scripts\python.exe"
) else (
    where python >nul 2>&1
    if not errorlevel 1 (
        set "PY_CMD=python"
    )
)

if "%PY_CMD%"=="" (
    echo [1/4] Python environment not found. Running setup.bat...
    call "%~dp0setup.bat"
    if not exist "backend\.venv\Scripts\python.exe" (
        echo       ERROR: Setup did not create backend\.venv\Scripts\python.exe.
        pause
        exit /b 1
    )
    set "PY_CMD=backend\.venv\Scripts\python.exe"
)

echo [1/4] Checking Python packages ^(%PY_CMD%^)...
"%PY_CMD%" -c "import importlib.util, sys; req=('fastapi','uvicorn','yfinance','pandas','pydantic'); sys.exit(0 if all(importlib.util.find_spec(m) for m in req) else 1)" >nul 2>&1
if errorlevel 1 (
    echo       MISSING required Python packages.
    echo       FIX: Run setup.bat ^(or pip install -r backend\requirements.txt^).
    echo.
    pause
    exit /b 1
)
echo       OK.

REM ---- [2/4] Check frontend node_modules (auto-install if absent) -
echo [2/4] Checking frontend dependencies...
if not exist "frontend\node_modules" (
    echo       frontend\node_modules missing -- running npm install...
    pushd "%~dp0frontend"
    call npm.cmd install --silent
    if errorlevel 1 (
        popd
        echo       ERROR: npm install failed. Check Node.js installation.
        pause
        exit /b 1
    )
    popd
)
echo       OK.

REM ---- [3/4] Ensure backend\.env exists (auto-heal from template) -
echo [3/4] Checking backend\.env...
if not exist "backend\.env" (
    if exist "backend\.env.example" (
        copy /Y "backend\.env.example" "backend\.env" >nul
        echo       Created backend\.env from .env.example ^(DATA_SOURCE=bhavcopy, DEMO_MODE=0^).
    ) else (
        echo       WARNING: backend\.env.example missing -- using code defaults.
    )
) else (
    echo       OK.
)

REM ---- [4/4] Detect running / stale services on 8000 & 5173 -------
echo [4/4] Checking running services ^(ports 8000 ^& 5173^)...
set "MW_UP=0"
set "FE_UP=0"

"%PY_CMD%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=1)" >nul 2>&1
if not errorlevel 1 set "MW_UP=1"

"%PY_CMD%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5173', timeout=1)" >nul 2>&1
if not errorlevel 1 set "FE_UP=1"

if "!MW_UP!"=="1" if "!FE_UP!"=="1" (
    echo       Stockiya is already running! Opening browser...
    start "" "http://127.0.0.1:5173"
    timeout /t 2 /nobreak >nul
    exit /b 0
)

REM Clear any stale/unresponsive listener occupying 8000 or 5173
if "!MW_UP!"=="0" (
    for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do (
        echo       Clearing stale process on port 8000 ^(PID %%p^)...
        taskkill /F /T /PID %%p >nul 2>&1
    )
)
if "!FE_UP!"=="0" (
    for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do (
        echo       Clearing stale process on port 5173 ^(PID %%p^)...
        taskkill /F /T /PID %%p >nul 2>&1
    )
)

echo.
echo ----------------------------------------------------------------
echo   Launching Stockiya services ^(minimized in taskbar^)...
echo ----------------------------------------------------------------

if "!MW_UP!"=="0" (
    echo   Starting middleware on http://127.0.0.1:8000 ...
    start "Stockiya middleware" /MIN /D "%~dp0" cmd /k "set PYTHONUNBUFFERED=1 && %PY_CMD% -m uvicorn middleware.main:app --host 127.0.0.1 --port 8000"
) else (
    echo   Middleware already running on http://127.0.0.1:8000 .
)

if "!FE_UP!"=="0" (
    echo   Starting frontend  on http://127.0.0.1:5173 ...
    start "Stockiya frontend" /MIN /D "%~dp0frontend" cmd /k "npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort"
) else (
    echo   Frontend already running on http://127.0.0.1:5173 .
)

echo.
echo Waiting for Stockiya API ^& UI to come online ^(up to 60s^)...
powershell -NoProfile -Command "$deadline=(Get-Date).AddSeconds(60); $mwOk=$false; $feOk=$false; while ((Get-Date) -lt $deadline) { if (-not $mwOk) { try { if ((Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $mwOk=$true; Write-Host '      [OK] Middleware is UP (http://127.0.0.1:8000)' } } catch {} }; if (-not $feOk) { try { if ((Invoke-WebRequest -Uri 'http://127.0.0.1:5173' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { $feOk=$true; Write-Host '      [OK] Frontend   is UP (http://127.0.0.1:5173)' } } catch {} }; if ($mwOk -and $feOk) { exit 0 }; Start-Sleep -Milliseconds 500 }; if (-not $mwOk) { Write-Host '      [ERR] Middleware did not respond on port 8000 within 60s.' }; if (-not $feOk) { Write-Host '      [ERR] Frontend did not respond on port 5173 within 60s.' }; exit 1"

if errorlevel 1 (
    echo.
    echo ERROR: One or more services failed to come up.
    echo        Restore the minimized "Stockiya middleware" / "Stockiya frontend"
    echo        window in your taskbar to view the exact error log.
    echo.
    pause
    exit /b 1
)

echo.
echo Opening http://127.0.0.1:5173 ...
start "" "http://127.0.0.1:5173"

echo.
echo ================================================================
echo   Stockiya is running.
echo   App:     http://127.0.0.1:5173
echo   API:     http://127.0.0.1:8000/docs
echo   Stop:    double-click stop.bat
echo ================================================================
echo.
timeout /t 2 /nobreak >nul
exit /b 0
