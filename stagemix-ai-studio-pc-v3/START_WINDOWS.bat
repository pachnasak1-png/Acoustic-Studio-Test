@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title StageMix AI Studio PC V3 Setup

echo ==========================================
echo       StageMix AI Studio PC V3
echo ==========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher ^(py.exe^) is missing.
  echo Please install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
  echo Keep Python 3.14 installed if you already use it; 3.11 can be installed alongside it.
  pause
  exit /b 1
)

py -3.11 --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 was not found. Your existing Python version will NOT be changed.
  where winget >nul 2>nul
  if errorlevel 1 (
    echo Windows Package Manager winget is unavailable.
    echo Install Python 3.11 x64 from:
    echo https://www.python.org/downloads/release/python-3119/
    pause
    exit /b 1
  )
  echo Attempting to install Python 3.11 x64 alongside existing Python versions...
  winget install --id Python.Python.3.11 --exact --scope user --silent --accept-package-agreements --accept-source-agreements
  if errorlevel 1 (
    echo Automatic Python 3.11 installation did not complete.
    echo Install Python 3.11 x64 manually, then run this file again.
    pause
    exit /b 1
  )
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python Launcher is not available after installation.
    echo Restart Windows or install Python 3.11 with the Python Launcher option.
    pause
    exit /b 1
  )
  py -3.11 --version >nul 2>nul
  if errorlevel 1 (
    echo Python 3.11 is not visible to the Python Launcher yet.
    echo Restart Windows, then run START_WINDOWS.bat again.
    pause
    exit /b 1
  )
)

echo Using:
py -3.11 --version
if not exist ".venv\Scripts\python.exe" (
  echo Creating isolated virtual environment with Python 3.11...
  py -3.11 -m venv .venv
  if errorlevel 1 goto :fail
)
set "PY=.venv\Scripts\python.exe"

echo.
echo Updating pip...
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto :fail

echo.
echo Checking NVIDIA driver...
where nvidia-smi >nul 2>nul
if not errorlevel 1 (
  nvidia-smi
  echo Installing PyTorch 2.5.1 with CUDA 12.1 support...
  "%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
  if errorlevel 1 (
    echo CUDA installation failed. Installing CPU PyTorch instead...
    "%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
    if errorlevel 1 goto :fail
  )
) else (
  echo NVIDIA driver utility not found. Installing CPU PyTorch...
  "%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
  if errorlevel 1 goto :fail
)

echo.
echo Installing StageMix Studio and Demucs...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo Verifying runtime and GPU...
"%PY%" -c "import torch,demucs,fastapi; print('PyTorch:',torch.__version__); print('Demucs:',getattr(demucs,'__version__','installed')); print('CUDA available:',torch.cuda.is_available()); print('GPU:',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU mode')"
if errorlevel 1 goto :fail

echo.
echo Starting StageMix AI Studio at http://127.0.0.1:8765
echo Keep this window open while using the Studio.
"%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8765
pause
exit /b 0

:fail
echo.
echo Setup failed. Check internet access, free disk space and Windows security prompts.
echo Python 3.14 and other existing Python installations have not been modified.
pause
exit /b 1
