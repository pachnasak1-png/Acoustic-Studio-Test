@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher not found. Install Python 3.10 or 3.11 from python.org and enable Add Python to PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating isolated StageMix environment...
  py -3.11 -m venv .venv
  if errorlevel 1 py -3.10 -m venv .venv
  if errorlevel 1 (
    echo Could not create venv. Please install Python 3.10 or 3.11.
    pause
    exit /b 1
  )
)
echo Installing / checking StageMix Studio and AI separator dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed. Check internet connection and Python version.
  pause
  exit /b 1
)
echo.
echo Starting StageMix AI Studio on http://127.0.0.1:8765
echo Keep this window open while using the Studio.
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8765
pause
