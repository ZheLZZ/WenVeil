@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3.11 -m venv .venv
  ) else (
    python -m venv .venv
  )
)

set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" -c "import PyInstaller, gradio, openai, lxml, pydantic, pytest, pystray, PIL" >nul 2>nul
if errorlevel 1 (
  "%PYTHON%" -m pip install -r requirements-dev.txt
  if errorlevel 1 goto :error
)

echo [1/2] Running tests...
"%PYTHON%" -m pytest -q
if errorlevel 1 goto :error

echo [2/2] Building WenVeil onedir package...
"%PYTHON%" -m PyInstaller --noconfirm --clean wenveil.spec
if errorlevel 1 goto :error

echo.
echo Build complete: dist\WenVeil\WenVeil.exe
pause
exit /b 0

:error
echo.
echo Build failed. Review the error output above.
pause
exit /b 1
