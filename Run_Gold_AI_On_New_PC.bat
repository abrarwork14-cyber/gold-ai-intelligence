@echo off
setlocal
title GOLD AI INTELLIGENCE - 1-Click Setup & Launch
cd /d "%~dp0"

echo ==================================================
echo   GOLD AI INTELLIGENCE - 1-CLICK LAUNCHER
echo ==================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.11+ is not installed on this PC. Install Python from python.org and re-run.
    pause
    exit /b 1
)

if not exist "venv\Scripts\python.exe" (
    echo [1/4] Creating Python virtual environment...
    python -m venv venv
    if errorlevel 1 (
        echo Failed to create virtual environment.
        pause
        exit /b 1
    )
    echo [2/4] Installing required Python libraries...
    venv\Scripts\python.exe -m pip install --upgrade pip
    venv\Scripts\pip.exe install -r requirements.txt
) else (
    echo [1/4] Python environment already ready.
)

if not exist "frontend\dist\index.html" (
    where npm >nul 2>nul
    if not errorlevel 1 (
        echo [3/4] Building frontend UI...
        pushd frontend
        call npm install
        call npm run build
        popd
    ) else (
        echo [WARNING] Node.js not found and frontend/dist missing. Install Node.js or copy frontend/dist folder.
    )
) else (
    echo [3/4] Production UI bundle already built.
)

echo [4/4] Starting GOLD AI server on http://127.0.0.1:8000 ...
start "GOLD AI - Server" cmd /k "cd /d "%~dp0backend" && "%~dp0venv\Scripts\uvicorn.exe" app.main:app --host 0.0.0.0 --port 8000"

timeout /t 4 /nobreak >nul
start "" "http://127.0.0.1:8000/"
echo GOLD AI is running! Keep the server window open while using the app.
