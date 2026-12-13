@echo off
cd /d "%~dp0" || goto failed
if not exist ".venv\Scripts\python.exe" (
  py -3 -I -m venv .venv || goto failed
)
.venv\Scripts\python.exe -I -c "import PySide6.QtWidgets" 2>nul
if errorlevel 1 (
  .venv\Scripts\python.exe -I -m pip install --only-binary=:all: PySide6==6.12.1 || goto failed
)
if not exist "tray.py" goto failed
start "" ".venv\Scripts\pythonw.exe" "%~dp0launch.py" || goto failed
exit /b
:failed
pause
