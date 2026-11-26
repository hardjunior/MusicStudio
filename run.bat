@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo A aplicacao ainda nao esta instalada. A executar install.bat ...
  call install.bat
  if errorlevel 1 exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0
