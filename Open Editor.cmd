@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto missing_python
if not exist ".venv\Scripts\pythonw.exe" goto missing_python
where node >nul 2>nul
if errorlevel 1 goto missing_node
".venv\Scripts\python.exe" -c "import audio_core, qt_manager, mach_led" >launcher-error.log 2>&1
if errorlevel 1 goto missing_dependencies
if not exist "website-state.json" (
    copy /y "website-state.example.json" "website-state.json" >nul
    if errorlevel 1 goto missing_settings
)
if /i "%~1"=="--check" exit /b 0
start "" ".venv\Scripts\pythonw.exe" "%~dp0manager_launcher.py"
exit /b 0

:missing_python
echo Python virtual environment is missing or incomplete.
goto setup_required
:missing_node
echo Node.js is missing from PATH. Install Node.js and reopen this window.
goto setup_required
:missing_dependencies
echo Python or its dependencies could not load:
type launcher-error.log
goto setup_required
:missing_settings
echo Could not create website-state.json from website-state.example.json.
goto setup_required
:setup_required
echo.
echo Run this from PowerShell in the extracted project folder:
echo powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
echo.
if /i not "%~1"=="--check" pause
exit /b 1
