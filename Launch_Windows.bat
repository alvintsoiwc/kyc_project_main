@echo off
REM Double-click to start the SoW Verification Agent launcher on Windows.
cd /d "%~dp0"
set PYTHONUTF8=1
where py >nul 2>nul && (py -3 launcher.py --ui & goto :end)
where python >nul 2>nul && (python launcher.py --ui & goto :end)
echo Python 3 was not found. Install it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH" during setup), then try again.
:end
pause
