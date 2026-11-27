@echo off
setlocal
cd /d "%~dp0"
title Music Studio - Criar executavel
if not exist ".venv\Scripts\python.exe" (
  call install.bat
  if errorlevel 1 exit /b 1
)
echo A instalar PyInstaller ...
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.10"
if errorlevel 1 (
  echo [ERRO] Nao foi possivel instalar o PyInstaller.
  pause
  exit /b 1
)

echo.
echo A criar o executavel (pode demorar alguns minutos) ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --noupx --windowed --icon assets/music_studio.ico --name MusicStudio ^
  --collect-all imageio_ffmpeg ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick ^
  --exclude-module PySide6.QtQml --exclude-module tkinter ^
  main.py
if errorlevel 1 (
  echo [ERRO] A criacao do executavel falhou.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo   Executavel criado em: dist\MusicStudio\MusicStudio.exe
echo   Copie a pasta dist\MusicStudio inteira para onde quiser.
echo ============================================================
pause
exit /b 0
