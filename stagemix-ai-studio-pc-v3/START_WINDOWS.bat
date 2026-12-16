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
  echo Install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
  pause
  exit /b 1
)

py -3.11 --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 was not found. Existing Python versions will NOT be changed.
  echo Install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
  pause
  exit /b 1
)

echo Using:
py -3.11 --version

REM Keep the virtual environment at a very short path to avoid Windows MAX_PATH errors.
set "VENV=C:\SMV3"
set "PY=%VENV%\Scripts\python.exe"
if not exist "%PY%" (
  if not exist "%VENV%" mkdir "%VENV%"
  echo Creating isolated Python 3.11 environment at %VENV% ...
  py -3.11 -m venv "%VENV%"
  if errorlevel 1 goto :fail
)

echo.
echo Updating pip...
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto :fail

echo.
echo Checking NVIDIA driver...
where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo NVIDIA driver utility nvidia-smi was not found.
  echo Install or repair the NVIDIA driver before continuing.
  goto :fail
)
nvidia-smi

echo.
echo Installing PyTorch 2.5.1 with CUDA 12.1 support...
"%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
if errorlevel 1 (
  echo CUDA PyTorch installation failed. Stopping instead of silently switching to CPU.
  goto :fail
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
echo Setup failed. Python 3.14 and other existing Python installations have not been modified.
pause
exit /b 1
