@echo off
rem interlyQ launcher for Windows. Double-click it.
rem First run: creates venv + installs requirements. Later runs: starts in seconds.
rem Re-installs automatically when requirements.txt changes. Starts Ollama if it isn't running.
setlocal
cd /d "%~dp0"
chcp 65001 >nul

rem --- pick Python 3.10+ (the "py" launcher first, then python on PATH) ---
set "PY="
for %%V in (3.13 3.12 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [X] Python 3.10+ is required.
  echo     Install it with:  winget install -e --id Python.Python.3.12
  echo     or from https://www.python.org/downloads/windows/  ^(tick "Add python.exe to PATH"^)
  pause
  exit /b 1
)

rem --- virtual environment + dependencies ---
if not exist "venv\Scripts\python.exe" (
  echo First run: creating the virtual environment...
  %PY% -m venv venv || (echo [X] Could not create venv. & pause & exit /b 1)
)
fc /b requirements.txt venv\.requirements.stamp >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies ^(one time, about 2 minutes^)...
  venv\Scripts\python.exe -m pip install --upgrade pip -q
  venv\Scripts\python.exe -m pip install -r requirements.txt || (echo [X] Install failed, see above. & pause & exit /b 1)
  copy /y requirements.txt venv\.requirements.stamp >nul
)

rem --- Ollama ---
curl -s -m 2 http://localhost:11434/api/tags >nul 2>&1
if errorlevel 1 (
  echo Starting Ollama...
  if exist "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe" (
    start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
  ) else (
    where ollama >nul 2>&1 && (start "" /b ollama serve >nul 2>&1) || echo [!] Ollama not found - see INSTALL_OLLAMA.md ^(the app still opens^).
  )
  for /l %%i in (1,1,10) do (
    curl -s -m 1 http://localhost:11434/api/tags >nul 2>&1 && goto :ollama_ready
    timeout /t 1 /nobreak >nul
  )
)
:ollama_ready

rem "run.bat debug" keeps this window open and shows any error messages
if /i "%~1"=="debug" (
  venv\Scripts\python.exe main.py
  pause
) else (
  echo Starting interlyQ - look for its icon in the taskbar tray.
  start "" venv\Scripts\pythonw.exe main.py
)
endlocal
