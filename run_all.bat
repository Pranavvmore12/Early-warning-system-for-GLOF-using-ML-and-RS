@echo off
REM Launcher for both sentinel module and main app. Double-click this file to start both servers without using PowerShell.
REM It prefers a local .venv at the workspace root if present; otherwise falls back to system python on PATH.

SET ROOT=%~dp0
SET ROOT=%ROOT:~0,-1%

REM Locate python executable: prefer .venv, then .venv (alternate), then system python
SET PY_EXE=
IF EXIST "%ROOT%\.venv\Scripts\python.exe" (
  SET PY_EXE="%ROOT%\.venv\Scripts\python.exe"
) ELSE IF EXIST "%ROOT%\venv\Scripts\python.exe" (
  SET PY_EXE="%ROOT%\venv\Scripts\python.exe"
) ELSE (
  SET PY_EXE=python
)

REM Optional: enable quick interval for scheduled fetches while testing (seconds)
REM To enable fast testing, uncomment the next line by removing REM
REM set FETCH_INTERVAL_SEC=10

REM Start sentinel module in a new window
start "Sentinel Module" %PY_EXE% "%ROOT%\sentinel_2 modue\app.py"

REM Small pause to let sentinel bind its port before starting main app
timeout /t 1 >nul

REM Start main app in a new window
start "Main App" %PY_EXE% "%ROOT%\app copy.py"

exit /b 0
