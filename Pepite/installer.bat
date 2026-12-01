@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title Installation de Pepite
color 0F
echo.
echo  ==========================================================
echo    OPUS - Installation (5 a 15 minutes, une seule fois)
echo  ==========================================================
echo.

rem ---------------------------------------------------------------
rem 1. Python 3.10 a 3.13
rem ---------------------------------------------------------------
call :find_python
if not defined PYEXE call :install_python
if not defined PYEXE goto :no_python
echo  [1/6] Python trouve : %PYEXE%

rem ---------------------------------------------------------------
rem 2. Environnement isole (.venv)
rem ---------------------------------------------------------------
set "VPY=%~dp0.venv\Scripts\python.exe"
if exist "%VPY%" (
  "%VPY%" -c "import sys" >nul 2>&1 || rmdir /s /q ".venv"
)
if not exist "%VPY%" (
  echo  [2/6] Creation de l'environnement Python...
  "%PYEXE%" -m venv ".venv"
  if errorlevel 1 goto :venv_error
) else (
  echo  [2/6] Environnement Python deja present : mise a jour.
)

rem ---------------------------------------------------------------
rem 3. Librairies
rem ---------------------------------------------------------------
echo  [3/6] Installation des librairies - patience, ca peut etre long...
"%VPY%" -m pip install --upgrade pip wheel --disable-pip-version-check -q
"%VPY%" -m pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 goto :pip_error
echo        Suivi de la personne qui parle - MediaPipe...
"%VPY%" -m pip install mediapipe --disable-pip-version-check -q
if errorlevel 1 echo        MediaPipe indisponible pour cette version de Python : le suivi du visage marche quand meme.

rem ---------------------------------------------------------------
rem 4. Carte graphique NVIDIA (optionnel)
rem ---------------------------------------------------------------
where nvidia-smi >nul 2>&1
if errorlevel 1 (
  echo  [4/6] Pas de carte NVIDIA detectee : Pepite utilisera le processeur.
) else (
  echo  [4/6] Carte NVIDIA detectee : installation des librairies CUDA - environ 1 Go...
  "%VPY%" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10" --disable-pip-version-check -q
  if errorlevel 1 echo        Echec : la transcription se fera sur le processeur.
)

rem ---------------------------------------------------------------
rem 5. FFmpeg, modeles de visage, modele de transcription
rem ---------------------------------------------------------------
echo  [5/6] Preparation de FFmpeg et des modeles d'IA...
"%VPY%" -m pepite --setup

rem ---------------------------------------------------------------
rem 6. Raccourci sur le Bureau
rem ---------------------------------------------------------------
echo  [6/6] Raccourci Pepite sur le Bureau et acces depuis le telephone...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Pepite.lnk')); $s.TargetPath=(Join-Path '%~dp0' 'Lancer_Pepite.bat'); $s.WorkingDirectory='%~dp0'; $s.IconLocation=(Join-Path '%~dp0' 'assets\pepite.ico'); $s.Save()" >nul 2>&1
echo        Windows va peut-etre demander une autorisation : clique sur OUI
echo        pour que ton telephone puisse ouvrir Pepite sur le Wi-Fi.
powershell -NoProfile -Command "Start-Process cmd -Verb RunAs -WindowStyle Hidden -ArgumentList '/c netsh advfirewall firewall delete rule name=Pepite & netsh advfirewall firewall add rule name=Pepite dir=in action=allow protocol=TCP localport=8765-8795 profile=any'" >nul 2>&1

echo.
echo  ==========================================================
echo    Installation terminee !
echo    Pour demarrer : double-clique sur Lancer_Pepite.bat
echo    ou sur le raccourci Pepite du Bureau.
echo  ==========================================================
echo.
choice /c ON /n /m "  Lancer Pepite maintenant ? [O = oui / N = non] "
if errorlevel 2 goto :eof
start "" "%~dp0Lancer_Pepite.bat"
goto :eof

rem ===============================================================
:find_python
set "PYEXE="
for %%V in (3.12 3.11 3.10 3.13) do (
  if not defined PYEXE (
    for /f "delims=" %%I in ('py -%%V -c "import sys; print(sys.executable)" 2^>nul') do set "PYEXE=%%I"
  )
)
if defined PYEXE goto :eof
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" "%ProgramFiles%\Python312\python.exe" "%ProgramFiles%\Python311\python.exe") do (
  if not defined PYEXE if exist %%P set "PYEXE=%%~P"
)
if defined PYEXE goto :eof
for /f "delims=" %%I in ('python -c "import sys; print(sys.executable if (3,10) <= sys.version_info[:2] < (3,14) else '')" 2^>nul') do set "PYEXE=%%I"
goto :eof

:install_python
echo  Python 3.12 n'est pas installe : installation automatique...
where winget >nul 2>&1
if errorlevel 1 goto :eof
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :find_python
goto :eof

:no_python
echo.
echo  Impossible d'installer Python automatiquement.
echo  1. Installe Python 3.12 depuis la page qui va s'ouvrir.
echo  2. IMPORTANT : coche la case "Add python.exe to PATH".
echo  3. Relance installer.bat.
start "" "https://www.python.org/downloads/release/python-3129/"
pause
exit /b 1

:venv_error
echo.
echo  Erreur pendant la creation de l'environnement Python.
echo  Supprime le dossier .venv puis relance installer.bat.
pause
exit /b 1

:pip_error
echo.
echo  Erreur pendant l'installation des librairies.
echo  Verifie ta connexion Internet puis relance installer.bat.
echo  Si ca recommence, fais une capture de cette fenetre.
pause
exit /b 1
