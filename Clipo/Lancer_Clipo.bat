@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title Clipo
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo.
  echo  Clipo n'est pas encore installe.
  echo  Double-clique d'abord sur installer.bat
  echo.
  pause
  exit /b 1
)
set "PATH=%~dp0ffmpeg;%~dp0ffmpeg\bin;%~dp0.venv\Scripts;%PATH%"
"%VPY%" -m clipo %*
if errorlevel 1 (
  echo.
  echo  Clipo s'est arrete avec une erreur.
  echo  Le detail est dans le fichier logs\clipo.log
  pause
)
