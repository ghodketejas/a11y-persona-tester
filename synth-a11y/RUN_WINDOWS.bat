@echo off
setlocal
cd /d "%~dp0"
echo [Synth A11y] Starting local development server...
if not exist ".venv\Scripts\python.exe" (
  echo Creating Python environment...
  py -m venv .venv
  if errorlevel 1 goto :error
)
echo Installing dependencies (first run may take longer)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error
echo Installing Playwright Chromium if needed...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto :error
echo.
echo Open http://127.0.0.1:8000 in your browser.
echo Press Ctrl+C in this window to stop the application.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
if errorlevel 1 goto :error
goto :end
:error
echo.
echo A step failed. Make sure Python 3.11+ is installed and available as 'py'.
pause
:end
endlocal
