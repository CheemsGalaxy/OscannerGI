@echo off
rem Builds Oscanner.exe in this folder, next to config.json and output.
cd /d "%~dp0"
.venv\Scripts\python -m PyInstaller oscanner.spec --noconfirm --distpath . --workpath build
pause
