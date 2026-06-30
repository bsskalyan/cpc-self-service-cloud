@echo off
setlocal
set "BACKEND_DIR=%~dp0"
cd /d "%BACKEND_DIR%"

set "PYTHON_EXE=%LOCALAPPDATA%\Microsoft\WindowsApps\python3.13.exe"
if not exist "%PYTHON_EXE%" (
    echo Python 3.13 was not found at %PYTHON_EXE%.
    echo Trying python.exe instead...
    set "PYTHON_EXE=python.exe"
)

echo Starting CPC Self-Service Cloud backend...
echo Using: %PYTHON_EXE%
"%PYTHON_EXE%" -m uvicorn main:app --host 127.0.0.1 --port 8000
