@echo off
setlocal EnableExtensions

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "BACKEND_DIR=%ROOT_DIR%\backend"
set "FRONTEND_DIR=%ROOT_DIR%\frontend"

echo ============================================================
echo Community Waste Reporting and Collection Coordination System
echo ============================================================
echo.

REM Ensure backend .env exists
if not exist "%BACKEND_DIR%\.env" (
    if exist "%BACKEND_DIR%\.env.example" (
        echo Creating backend\.env from .env.example...
        copy /Y "%BACKEND_DIR%\.env.example" "%BACKEND_DIR%\.env" >nul
    )
)

REM Ensure frontend .env exists
if not exist "%FRONTEND_DIR%\.env" (
    if exist "%FRONTEND_DIR%\.env.example" (
        echo Creating frontend\.env from .env.example...
        copy /Y "%FRONTEND_DIR%\.env.example" "%FRONTEND_DIR%\.env" >nul
    )
)

REM Ensure Python virtual environment exists
if not exist "%BACKEND_DIR%\.venv\Scripts\python.exe" (
    echo Creating Python virtual environment and installing backend dependencies...
    pushd "%BACKEND_DIR%"
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create Python virtual environment. Ensure Python is in PATH.
        popd
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install backend requirements.
        popd
        pause
        exit /b 1
    )
    popd
)

REM Seed initial development data on first run if database does not exist yet
if not exist "%BACKEND_DIR%\instance\evsel_waste.db" (
    echo Initializing SQLite database with development sample accounts and areas...
    pushd "%BACKEND_DIR%"
    ".venv\Scripts\python.exe" -m app.seed
    popd
)

REM Ensure frontend node_modules exists
if not exist "%FRONTEND_DIR%\node_modules" (
    echo Installing frontend dependencies...
    pushd "%FRONTEND_DIR%"
    call npm install
    if errorlevel 1 (
        echo [ERROR] Failed to install frontend dependencies. Ensure Node.js/npm is in PATH.
        popd
        pause
        exit /b 1
    )
    popd
)

REM Detect active IPv4 address for LAN display
set "LAN_IP=<PC-LAN-IP>"
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -First 1 -ExpandProperty IPAddress)" 2^>nul`) do (
    if not "%%I"=="" set "LAN_IP=%%I"
)

echo.
echo Starting Flask Backend on 0.0.0.0:5000 ...
start "Evsel Backend (Flask)" cmd /k cd /d "%BACKEND_DIR%" ^&^& ".venv\Scripts\python.exe" run.py

echo Starting React Vite Frontend on 0.0.0.0:5173 ...
start "Evsel Frontend (Vite)" cmd /k cd /d "%FRONTEND_DIR%" ^&^& npm run dev

echo.
echo Both servers are launching in separate windows.
echo Open on this PC:        http://localhost:5173
echo Open on phone (Wi-Fi):  http://%LAN_IP%:5173
echo Backend health check:   http://%LAN_IP%:5000/api/health
echo.
pause
