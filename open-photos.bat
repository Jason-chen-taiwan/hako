@echo off
rem Double-click: open the photo library in the browser. Close this window to stop it.
cd /d "%~dp0"
set "LIB="
if not exist "%USERPROFILE%\.photomgr-library" set /p "LIB=First run - photo library folder: a new folder, or the one your photos are already in: "
start "" /min cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000/"
if defined LIB (python -m photomgr serve "%LIB%") else (python -m photomgr serve)
pause
