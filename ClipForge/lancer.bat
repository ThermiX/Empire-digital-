@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title ClipForge
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo.
  echo  ClipForge n'est pas encore installe.
  echo  Double-clique d'abord sur installer.bat
  echo.
  pause
  exit /b 1
)
echo  Verification des mises a jour de yt-dlp...
"%VPY%" -m pip install -U -q "yt-dlp[default,curl-cffi]" --disable-pip-version-check --timeout 8 --retries 1 >nul 2>&1
set "PATH=%~dp0.venv\Scripts;%PATH%"
"%VPY%" -m clipforge %*
if errorlevel 1 (
  echo.
  echo  ClipForge s'est arrete avec une erreur. Fais une capture de cette fenetre si besoin.
  pause
)
