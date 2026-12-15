@rem Start llm locally from any working directory.
@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" "scripts\launch.py" llm
if not errorlevel 1 exit /b 0
echo For an existing LLM environment set AI_LLM_PYTHON in backend\.env.
:setup
echo For a new or moved project run: python scripts\setup.py --offline
pause
exit /b 1
