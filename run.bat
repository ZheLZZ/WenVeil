@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
  set "PYTHON=.venv\Scripts\python.exe"
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3.11 -m venv .venv
  ) else (
    python -m venv .venv
  )
  set "PYTHON=.venv\Scripts\python.exe"
  "%PYTHON%" -m pip install -r requirements.txt
)

"%PYTHON%" -c "import gradio, openai, lxml, pydantic" >nul 2>nul
if errorlevel 1 (
  "%PYTHON%" -m pip install -r requirements.txt
  if errorlevel 1 goto :error
)

"%PYTHON%" app.py
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo Startup failed. Review the error output above.
pause
exit /b 1
