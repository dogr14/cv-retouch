@echo off
setlocal
cd /d "%~dp0"
"local\env\.venv\Scripts\python.exe" -B -X utf8 src\scripts\retouch_job.py new --open
if errorlevel 1 pause
