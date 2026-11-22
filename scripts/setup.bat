@echo off
REM One-time setup for Windows: creates venv, installs packages, creates .env
cd /d "%~dp0\.."

if exist venv\Scripts\python.exe (
  echo Virtual environment already exists: venv\
) else (
  echo Creating virtual environment...
  py -3.12 -m venv venv 2>nul || py -3.11 -m venv venv 2>nul || py -3.13 -m venv venv 2>nul || py -3 -m venv venv 2>nul || python -m venv venv
  if not exist venv\Scripts\python.exe (
    echo.
    echo Python was not found. Install Python 3.12 from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" during installation, then run this again.
    exit /b 1
  )
)

echo Installing Python packages (first time takes a few minutes)...
venv\Scripts\python.exe -m pip install --upgrade pip --quiet
venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1

if not exist .env (
  copy .env.example .env >nul
  echo Created .env from .env.example
)

echo.
echo Setup complete.
echo   1. Put your Groq API key in .env  (LLM_API_KEY=...)
echo   2. Press F5 in VS Code ("Run Academic Assistant"), or run: venv\Scripts\python run.py
