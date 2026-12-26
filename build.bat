@echo off
rem Builds the portable Oscanner.exe and, with Inno Setup 6, the installer. Both land in this folder.
cd /d "%~dp0"
.venv\Scripts\python -m PyInstaller oscanner.spec --noconfirm --distpath . --workpath build\onefile || goto end
set ONEDIR=1
.venv\Scripts\python -m PyInstaller oscanner.spec --noconfirm --distpath dist --workpath build\folder || goto end
for /f %%v in ('.venv\Scripts\python -c "import oscanner; print(oscanner.__version__)"') do set VERSION=%%v
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" (echo Inno Setup 6 not found: no installer made & goto end)
"%ISCC%" /Q /DVersion=%VERSION% installer.iss
:end
pause
