@echo off
rem Ghost SMS: one-time setup on Windows (no Docker). Run from this folder in cmd.
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11+ from python.org and tick "Add python.exe to PATH".
  exit /b 1
)
if not exist .venv (
  python -m venv .venv || exit /b 1
)
call .venv\Scripts\python.exe -m pip install --upgrade pip || exit /b 1
call .venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
if not exist .env (
  copy .env.example .env >nul
  echo Created .env from .env.example. Open it in Notepad and set DATABASE_URL, ADMIN_PASSWORD, SESSION_SECRET, ADMIN_TOKEN and UPSTREAM_TOKEN.
) else (
  echo .env already exists, left unchanged.
)
echo Setup done. Next: edit .env, then run run.bat
