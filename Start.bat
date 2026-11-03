@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python is not installed or not in PATH.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b
)
python -c "import PySide6" >nul 2>nul
if errorlevel 1 (
  echo Installing PySide6, please wait a minute...
  python -m pip install -r requirements.txt
)
start "" pythonw mineberry_overlay.py
