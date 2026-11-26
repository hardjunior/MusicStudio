@echo off
setlocal
cd /d "%~dp0"
title Music Studio - Instalacao
echo ============================================================
echo   MUSIC STUDIO - instalacao automatica
echo ============================================================
echo.

rem --- procura Python 3.12 a 3.14 ---------------------------------------
set "PYEXE="
for %%V in (3.14 3.13 3.12) do (
  if not defined PYEXE (
    py -%%V -c "import sys" >nul 2>&1 && set "PYEXE=py -%%V"
  )
)
if not defined PYEXE (
  python -c "import sys; sys.exit(0 if (3,12)<=sys.version_info[:2]<=(3,14) else 1)" >nul 2>&1 && set "PYEXE=python"
)
if not defined PYEXE (
  echo [ERRO] Nao foi encontrado Python 3.12, 3.13 ou 3.14.
  echo        Instale em https://www.python.org/downloads/windows/
  echo        e marque "Add python.exe to PATH" ou instale o "py launcher".
  pause
  exit /b 1
)
echo Python encontrado: %PYEXE%
%PYEXE% --version

rem --- ambiente virtual -------------------------------------------------
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo A criar o ambiente virtual .venv ...
  %PYEXE% -m venv .venv
  if errorlevel 1 (
    echo [ERRO] Nao foi possivel criar o ambiente virtual.
    pause
    exit /b 1
  )
)

echo.
echo A instalar dependencias (PySide6, NumPy, SciPy, FFmpeg) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERRO] A instalacao das dependencias falhou. Verifique a ligacao a Internet.
  pause
  exit /b 1
)

echo.
echo A verificar a instalacao ...
".venv\Scripts\python.exe" -c "import PySide6, numpy, scipy, imageio_ffmpeg; from audio_engine import find_ffmpeg; f=find_ffmpeg(); print('FFmpeg:', f); raise SystemExit(0 if f else 1)"
if errorlevel 1 (
  echo [ERRO] Verificacao falhou (FFmpeg ou bibliotecas em falta).
  pause
  exit /b 1
)

echo.
echo ============================================================
echo   Instalacao concluida. Para abrir: run.bat
echo   (opcional) criar .exe: build_exe.bat
echo ============================================================
pause
exit /b 0
