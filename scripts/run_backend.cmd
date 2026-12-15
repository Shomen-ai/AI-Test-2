@rem Start backend locally from any working directory.
@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" "scripts\launch.py" backend
if not errorlevel 1 exit /b 0
echo Check that port 8000 is free and the application is configured.
:setup
echo For a new or moved project run: python scripts\setup.py --offline
pause
exit /b 1
