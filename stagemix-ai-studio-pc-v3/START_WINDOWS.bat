@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title StageMix AI Studio PC V3

echo ==========================================
echo       StageMix AI Studio PC V3
echo ==========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher (py.exe) is missing.
  echo Install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
  goto :fail
)

py -3.11 --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 was not found. Existing Python versions will NOT be changed.
  echo Install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
  goto :fail
)

REM Keep Python packages, model weights and pip downloads beside this app folder.
REM Extract the project to a drive with at least 10 GB free before first setup.
set "VENV=%~dp0.runtime"
set "PY=%VENV%\Scripts\python.exe"
set "TORCH_HOME=%VENV%\torch-cache"
set "PIP_NO_CACHE_DIR=1"

if not exist "%PY%" (
  echo Checking free space on the app drive...
  py -3.11 -c "import shutil,sys; p=shutil.disk_usage(sys.argv[1]); print(f\x27Free space: {p.free/1024**3:.1f} GB\x27); sys.exit(0 if p.free>=10*1024**3 else 2)" "%~dp0"
  if errorlevel 1 (
    echo At least 10 GB free space is required. Move this app folder to a roomier drive and try again.
    goto :fail
  )
  echo Creating isolated Python 3.11 environment at %VENV% ...
  if not exist "%VENV%" mkdir "%VENV%"
  py -3.11 -m venv "%VENV%"
  if errorlevel 1 goto :fail
)

echo.
echo Checking existing StageMix installation...
where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo NVIDIA driver utility nvidia-smi was not found.
  echo Install or repair the NVIDIA driver before continuing.
  goto :fail
)

REM Skip all downloads when the complete CUDA runtime is already installed.
"%PY%" -c "import torch,torchaudio,demucs,fastapi,uvicorn,multipart,imageio_ffmpeg,librosa,soundfile; assert torch.cuda.is_available(), 'CUDA is not available'; print('Ready:',torch.__version__,'| GPU:',torch.cuda.get_device_name(0))" >nul 2>nul
if errorlevel 1 goto :install

echo Existing CUDA runtime is ready. Skipping dependency installation.
goto :launch

:install
echo.
echo Installing StageMix dependencies (first run or incomplete installation)...
"%PY%" -m pip install --no-cache-dir --upgrade pip
if errorlevel 1 goto :fail

echo.
echo Installing PyTorch 2.5.1 with CUDA 12.1 support...
"%PY%" -m pip install --no-cache-dir torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
if errorlevel 1 (
  echo CUDA PyTorch installation failed. Stopping instead of silently switching to CPU.
  goto :fail
)

echo.
echo Installing StageMix Studio and Demucs...
"%PY%" -m pip install --no-cache-dir -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo Verifying the complete CUDA runtime...
"%PY%" -c "import torch,torchaudio,demucs,fastapi,uvicorn,multipart,imageio_ffmpeg,librosa,soundfile; assert torch.cuda.is_available(), 'CUDA is not available'; print('PyTorch:',torch.__version__); print('GPU:',torch.cuda.get_device_name(0))"
if errorlevel 1 (
  echo Runtime verification failed. Review the error above; StageMix will not start in CPU fallback mode.
  goto :fail
)

:launch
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
