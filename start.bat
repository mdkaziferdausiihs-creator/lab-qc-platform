@echo off
rem Double-click to start the Lab QC Platform (needs Python 3.10+ installed once).
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed.
  echo Install Python 3.10 or newer from https://www.python.org/downloads/
  echo and tick "Add Python to PATH" in the installer. Then run this file again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo First run: setting things up. This takes a minute or two...
  python -m venv .venv
  if errorlevel 1 goto fail
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)

".venv\Scripts\python.exe" run.py %*
pause
exit /b 0

:fail
echo Setup failed. Read the messages above.
pause
exit /b 1
