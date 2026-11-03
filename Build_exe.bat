@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconsole --onefile --name MineBerryOverlay mineberry_overlay.py
echo.
echo Done: the executable is in the dist\ folder
pause
