@echo off
rem Windows: first run creates the environment and installs packages; later runs just start the app.
cd /d "%~dp0"
chcp 65001 >nul
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (echo Python 3.11 or newer is required: https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^) & pause & exit /b 1)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11, 5) else 1)" || (echo Your Python is older than 3.11.5. Install Python 3.12 or 3.13 from https://www.python.org/downloads/ & pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" (
  echo Creating the environment...
  %PY% -m venv .venv || (pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt -c constraints.txt || (pause & exit /b 1)
)
if not exist ".env" copy ".env.example" ".env" >nul && echo Created .env  -  put your OPENAI_API_KEY in it to enable the agents.
".venv\Scripts\python.exe" run.py
pause
