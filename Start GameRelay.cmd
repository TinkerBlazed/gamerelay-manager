@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1 || (echo Install Python 3.13 from python.org first. & pause & exit /b 1)
  py -3.13 -m venv .venv || (echo Could not create virtual environment. & pause & exit /b 1)
)
if not exist ".venv\gamerelay-deps-v1" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Dependency installation failed. & pause & exit /b 1)
  echo installed>".venv\gamerelay-deps-v1"
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0relay_manager.py" %*
