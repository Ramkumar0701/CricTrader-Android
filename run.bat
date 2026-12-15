
@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title CricTrader v1.58.23

echo.
echo ==============================================
echo          CRICTRADER v1.58.23
echo ==============================================
echo Project: %CD%
echo.

echo [1/6] Checking Python launcher...
where py
if errorlevel 1 (
    echo ERROR: Python launcher not found.
    goto FAILED
)

echo.
echo [2/6] Checking project files...
if not exist "requirements.txt" (
    echo ERROR: requirements.txt missing.
    goto FAILED
)
if not exist "streamlit_app.py" (
    echo ERROR: streamlit_app.py missing.
    goto FAILED
)

echo.
echo [3/6] Checking authentication setup...
if not exist "auth_config.json" (
    echo First-run setup: create username, password, and Gmail OTP configuration.
    py -3 setup_auth.py
    if errorlevel 1 goto FAILED
)

echo.
echo [4/6] Checking virtual environment...
if not exist "venv\Scripts\python.exe" (
    py -3 -m venv venv
    if errorlevel 1 goto FAILED
)

set "PY=%CD%\venv\Scripts\python.exe"

echo.
echo [5/6] Installing requirements...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto FAILED

echo.
echo [6/6] Installing Playwright Chromium...
"%PY%" -m playwright install chromium
if errorlevel 1 goto FAILED

echo.
echo Starting CricTrader...
echo Keep this window open.
echo.

"%PY%" -m streamlit run streamlit_app.py

echo.
echo CricTrader stopped. Exit code: %ERRORLEVEL%
goto END

:FAILED
echo.
echo ==============================================
echo STARTUP FAILED. Please share this error.
echo ==============================================

:END
echo.
echo Press any key to close this window...
pause >nul
exit /b
