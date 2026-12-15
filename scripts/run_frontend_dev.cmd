@rem Start frontend_dev locally from any working directory.
@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
cd frontend || exit /b 1
call npm.cmd --offline --no-audit --no-fund run dev -- --host 127.0.0.1 --port 5173 --strictPort
if not errorlevel 1 exit /b 0
echo Check Node.js x64, npm and frontend\offline\win-x64.
pause
exit /b 1
