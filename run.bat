@echo off
REM ========================================================================
REM WTP Simulator Launcher (Windows)
REM ========================================================================
REM One-click launcher that checks dependencies and starts the Streamlit app
REM ========================================================================

setlocal enabledelayedexpansion

echo ========================================================================
echo  WTP Simulator - Water Treatment Design Tool
echo ========================================================================
echo.

REM Get the directory where this batch file is located
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

REM Check if Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found in PATH
    echo.
    echo Please install Python 3.9+ from https://python.org
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

REM Check Python version (3.9+)
for /f "tokens=2 delims=. " %%a in ('python --version 2^>^&1') do set PY_VER=%%a
for /f "tokens=3 delims=. " %%b in ('python --version 2^>^&1') do set PY_MINOR=%%b

if %PY_VER% LSS 3 (
    echo [ERROR] Python 3.9+ required, found %PY_VER%.%PY_MINOR%
    pause
    exit /b 1
)
if %PY_VER% EQU 3 if %PY_MINOR% LSS 9 (
    echo [ERROR] Python 3.9+ required, found 3.%PY_MINOR%
    pause
    exit /b 1
)

echo [OK] Python %PY_VER%.%PY_MINOR% detected

REM Check for required packages
echo.
echo [CHECK] Checking dependencies...

set MISSING=
python -c "import streamlit" >nul 2>&1 || set MISSING=!MISSING! streamlit
python -c "import pandas" >nul 2>&1 || set MISSING=!MISSING! pandas
python -c "import plotly" >nul 2>&1 || set MISSING=!MISSING! plotly
python -c "import reportlab" >nul 2>&1 || set MISSING=!MISSING! reportlab

if not "!MISSING!"=="" (
    echo [WARN] Missing packages:!MISSING!
    echo.
    choice /C YN /M "Install missing packages now? [Y/N]"
    if errorlevel 2 (
        echo [ERROR] Cannot run without required packages
        pause
        exit /b 1
    )
    echo [INSTALL] Installing packages...
    python -m pip install --quiet !MISSING!
    if errorlevel 1 (
        echo [ERROR] Installation failed
        pause
        exit /b 1
    )
    echo [OK] Installation complete
)

REM Verify app.py exists
if not exist "app.py" (
    echo [ERROR] app.py not found in %SCRIPT_DIR%
    pause
    exit /b 1
)

REM Launch Streamlit
echo.
echo [LAUNCH] Launching WTP Simulator...
echo    App: %SCRIPT_DIR%app.py
echo    Press Ctrl+C to stop
echo.

python -m streamlit run app.py ^
    --server.headless false ^
    --browser.gatherUsageStats false

if errorlevel 1 (
    echo.
    echo [ERROR] Streamlit exited with an error
    pause
)
