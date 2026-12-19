@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title StageMix AI Studio PC V3

echo ==========================================
echo       StageMix AI Studio PC V3
echo ==========================================
echo.

REM Reuse an already-running StageMix server instead of starting a second copy on port 8765.
set "POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
set "CURL=%SystemRoot%\System32\curl.exe"
if exist "%CURL%" goto :curl_health
goto :powershell_health
:curl_health
"%CURL%" --noproxy "*" --fail --silent --max-time 2 http://127.0.0.1:8765/api/ping 2>nul | findstr /i /c:"true" | findstr /i /c:"StageMix-PC-V3-20261219-SECTION-COUNTIN-5" >nul
if not errorlevel 1 goto :already_running
:powershell_health
if not exist "%POWERSHELL%" goto :python_setup
"%POWERSHELL%" -NoProfile -Command "try { $r = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/ping' -TimeoutSec 2; if ($r.ok -eq $true -and $r.build -eq 'StageMix-PC-V3-20261219-SECTION-COUNTIN-5') { exit 0 } } catch {}; exit 1" >nul 2>nul
if not errorlevel 1 goto :already_running
if not exist "%POWERSHELL%" goto :python_setup
"%POWERSHELL%" -NoProfile -Command "$c = New-Object System.Net.Sockets.TcpClient; try { $c.Connect('127.0.0.1',8765); exit 0 } catch { exit 1 } finally { $c.Close() }" >nul 2>nul
if not errorlevel 1 goto :port_in_use

:python_setup
REM Reuse the existing project .venv and preserve PyTorch's default user model cache.
REM A fresh environment needs at least 10 GB free on this drive.
set "VENV=%~dp0.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PIP_NO_CACHE_DIR=1"

if exist "%PY%" goto :check_gpu

where py >nul 2>nul
if errorlevel 1 goto :check_python_command

py -3.11 --version >nul 2>nul
if not errorlevel 1 goto :use_py_launcher

:check_python_command
where python >nul 2>nul
if errorlevel 1 goto :no_python
python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3,11) else 1)" >nul 2>nul
if errorlevel 1 goto :no_python311
set "PY_CMD=python"
goto :python_ready

:use_py_launcher
set "PY_CMD=py -3.11"

:python_ready

echo Checking free space on the app drive...
%PY_CMD% -c "import shutil,sys; p=shutil.disk_usage('.'); print('Free space: %%.1f GB' %% (p.free/1024**3)); sys.exit(0 if p.free>=10*1024**3 else 2)"
if errorlevel 1 goto :low_space
if not exist "%VENV%" mkdir "%VENV%"
%PY_CMD% -m venv "%VENV%"
if errorlevel 1 goto :fail

:check_gpu
echo.
echo Checking NVIDIA driver...
where nvidia-smi >nul 2>nul
if errorlevel 1 goto :no_nvidia

REM Skip downloads when the complete CUDA runtime is already installed.
"%PY%" -c "import torch,torchaudio,demucs,fastapi,uvicorn,multipart,imageio_ffmpeg,librosa,soundfile; assert torch.cuda.is_available(), 'CUDA is not available'; print('Ready:',torch.__version__,'| GPU:',torch.cuda.get_device_name(0))" >nul 2>nul
if not errorlevel 1 goto :launch

:install
echo.
echo Installing StageMix dependencies (first run or incomplete installation)...
"%PY%" -m pip install --no-cache-dir --upgrade pip
if errorlevel 1 goto :fail

echo.
echo Installing PyTorch 2.5.1 with CUDA 12.1 support...
"%PY%" -m pip install --no-cache-dir torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
if errorlevel 1 goto :cuda_install_failed

echo.
echo Installing StageMix Studio and Demucs...
"%PY%" -m pip install --no-cache-dir -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo Verifying the complete CUDA runtime...
"%PY%" -c "import torch,torchaudio,demucs,fastapi,uvicorn,multipart,imageio_ffmpeg,librosa,soundfile; assert torch.cuda.is_available(), 'CUDA is not available'; print('PyTorch:',torch.__version__); print('GPU:',torch.cuda.get_device_name(0))"
if errorlevel 1 goto :runtime_failed
goto :launch

:no_python
echo Python 3.11 x64 was not found.
echo Install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
goto :fail

:no_python311
echo Python 3.11 was not found. Existing Python versions will NOT be changed.
echo Install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/
goto :fail

:low_space
echo At least 10 GB free space is required on this drive.
goto :fail

:no_nvidia
echo NVIDIA driver utility nvidia-smi was not found.
echo Install or repair the NVIDIA driver before continuing.
goto :fail

:cuda_install_failed
echo CUDA PyTorch installation failed. Stopping instead of silently switching to CPU.
goto :fail

:runtime_failed
echo Runtime verification failed. StageMix will not start in CPU fallback mode.
goto :fail

:launch
echo.
echo Starting StageMix AI Studio at http://127.0.0.1:8765
echo Keep this window open while using the Studio.
"%PY%" -m uvicorn app:app --host 127.0.0.1 --port 8765
pause
exit /b 0

:already_running
echo.
echo An existing StageMix server is already running at http://127.0.0.1:8765
echo Reusing it. No second server or extra Python environment will be started.
if defined STAGEMIX_TEST_NO_BROWSER goto :already_running_done
start "" "http://127.0.0.1:8765"
:already_running_done
exit /b 0

:port_in_use
echo.
echo Port 8765 is already in use by another or incompatible StageMix version.
echo StageMix did not start a second server. Close the old StageMix terminal or other program, then retry.
if defined STAGEMIX_TEST_NO_BROWSER exit /b 1
pause
exit /b 1

:fail
echo.
echo Setup failed. Python 3.14 and other existing Python installations have not been modified.
pause
exit /b 1
