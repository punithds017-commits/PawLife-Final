@echo off
cd /d "%~dp0"
REM PawLife quick-start for Windows
REM Requirements: Python 3.9 or newer (https://python.org)

echo === PawLife setup ===

REM Create virtual environment if it doesn't exist
if not exist venv (
    echo Creating virtual environment...
    python -m venv venv
    if errorlevel 1 (
        echo ERROR: Python not found. Install Python 3.9+ from https://python.org
        pause & exit /b 1
    )
)

REM Activate and install dependencies
call venv\Scripts\activate.bat

echo Installing dependencies...
pip install -r requirements.txt --quiet

REM Copy .env.example to .env if .env doesn't exist
if not exist .env (
    copy .env.example .env >nul
    echo .env created from .env.example - edit it to add optional API keys.
)

echo.
echo === Starting PawLife ===
echo Open http://127.0.0.1:5000 in your browser
echo Press Ctrl+C to stop.
echo.

python app.py
pause
