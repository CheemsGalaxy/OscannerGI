@echo off
rem Genshin runs as administrator, so the scanner must too: Windows may ask.
rem Options are passed on, e.g.: scan.bat --only weapons
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%* ' -Verb RunAs"
  exit /b
)
cd /d "%~dp0"
.venv\Scripts\python -m oscanner scan %*
pause
