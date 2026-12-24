@echo off
setlocal
cd /d "%~dp0"
if not exist "local\env\.venv\Scripts\python.exe" (
  echo Missing cv-retouch virtual environment. See docs\retouch.md.
  pause
  exit /b 1
)
echo Starting local review desk. Keep this window open. Press Ctrl+C to stop.
"local\env\.venv\Scripts\python.exe" -B -u src\scripts\review_web.py --auto-port --open
if errorlevel 1 pause
