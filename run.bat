@echo off
rem Ghost SMS: start on Windows (no Docker). Reads settings from .env in this folder.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  exit /b 1
)
if not exist .env (
  echo Missing .env. Run setup.bat and edit .env.
  exit /b 1
)
if "%PORT%"=="" set PORT=8000
echo Ghost SMS web UI: http://localhost:%PORT%   SMPP: port 2775 (SMPP_PORT in .env)
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port %PORT% --workers 1 --env-file .env
