@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher not found. Install Python 3.11 64-bit from python.org and enable Add Python to PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating isolated StageMix environment...
  py -3.11 -m venv .venv
  if errorlevel 1 (
    echo Could not create virtual environment. Install Python 3.11 64-bit.
    pause
    exit /b 1
  )
)
set "PY=.venv\Scripts\python.exe"
echo Updating pip...
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto :install_error

echo.
echo Checking NVIDIA driver...
where nvidia-smi >nul 2>nul
if not errorlevel 1 (
  nvidia-smi
  echo Attempting CUDA-enabled PyTorch 2.5.1 for NVIDIA GPUs...
  "%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
  if errorlevel 1 (
    echo CUDA wheel install failed. Falling back to CPU PyTorch...
    "%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
    if errorlevel 1 goto :install_error
  )
) else (
  echo NVIDIA driver not detected. Installing CPU PyTorch...
  "%PY%" -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
  if errorlevel 1 goto :install_error
)

echo.
echo Installing StageMix Studio and Demucs...
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :install_error

echo.
echo Verifying AI runtime...
"%PY%" -c "import torch; print('PyTorch:',torch.__version__); print('CUDA available:',torch.cuda.is_available()); print('GPU:',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU mode')"
if errorlevel 1 goto :install_error

echo.
echo Starting StageMix AI Studio on http://127.0.0.1:8765
echo Keep this window open while using the Studio.
"%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8765
pause
exit /b 0

:install_error
echo.
echo Installation failed. Check internet access, free disk space, and Python 3.11 64-bit.
pause
exit /b 1
