@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 goto create
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" goto create_direct
echo Python 3.13 is needed to run the GameRelay setup wizard.
where winget >nul 2>&1 || (echo Install Python 3.13 from python.org, then run this launcher again. & pause & exit /b 1)
choice /c YN /n /m "Install official Python 3.13 via WinGet now? [Y/N] "
if errorlevel 2 exit /b 1
winget install --id Python.Python.3.13 --exact --source winget
if errorlevel 1 (echo Python installation did not complete. & pause & exit /b 1)
py -3.13 -c "import sys" >nul 2>&1
if not errorlevel 1 goto create
if exist "%LocalAppData%\Programs\Python\Python313\python.exe" goto create_direct
echo Python installed. Close this window and reopen the launcher to refresh PATH.
pause
exit /b 1
:create
py -3.13 -m venv .venv || (echo Could not create virtual environment. & pause & exit /b 1)
goto deps
:create_direct
"%LocalAppData%\Programs\Python\Python313\python.exe" -m venv .venv || (echo Could not create virtual environment. & pause & exit /b 1)
:deps
if not exist ".venv\gamerelay-deps-v2" (
  echo Installing GameRelay dependencies. First launch can take a few minutes.
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-compile -r requirements.txt || (echo Dependency installation failed. & pause & exit /b 1)
  echo installed>".venv\gamerelay-deps-v2"
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0relay_manager.py" %*
