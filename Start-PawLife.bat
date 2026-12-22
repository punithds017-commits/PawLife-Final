@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto run
where py >nul 2>&1
if errorlevel 1 goto python
py -3.12 install.py
if errorlevel 1 goto failed
goto run
:python
python install.py
if errorlevel 1 goto failed
:run
echo Open http://127.0.0.1:5000/ai/assistant after the server starts.
".venv\Scripts\python.exe" app.py
if not errorlevel 1 exit /b 0
:failed
echo Check START-HERE.md for setup and troubleshooting.
pause
exit /b 1
