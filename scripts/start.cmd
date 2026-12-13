@rem Start the local FastAPI server and built Vue interface with one model worker.
@echo off
cd /d "%~dp0..\backend" || exit /b 1
"..\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
