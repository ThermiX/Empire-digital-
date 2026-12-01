@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title Pepite
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo.
  echo  Pepite n'est pas encore installe.
  echo  Double-clique d'abord sur installer.bat
  echo.
  pause
  exit /b 1
)
echo  Mise a jour de l'outil de telechargement des liens...
"%VPY%" -m pip install -U -q "yt-dlp[default,curl-cffi]" --disable-pip-version-check --timeout 8 --retries 1 >nul 2>&1
set "PATH=%~dp0ffmpeg;%~dp0ffmpeg\bin;%~dp0.venv\Scripts;%PATH%"
"%VPY%" -m pepite %*
if errorlevel 1 (
  echo.
  echo  Pepite s'est arrete avec une erreur.
  echo  Le detail est dans le fichier logs\pepite.log
  pause
)
