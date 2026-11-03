@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python n'est pas installe ou pas dans le PATH.
  echo Installe-le depuis https://www.python.org/downloads/ en cochant "Add python.exe to PATH".
  pause
  exit /b
)
python -c "import PySide6" >nul 2>nul
if errorlevel 1 (
  echo Installation de PySide6, patiente une minute...
  python -m pip install -r requirements.txt
)
start "" pythonw mineberry_overlay.py
