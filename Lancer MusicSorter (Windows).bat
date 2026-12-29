@echo off
setlocal
cd /d "%~dp0"
title MusicSorter

rem Deja installe pour cette version : demarrage direct
if exist ".venv\Scripts\pythonw.exe" if exist ".venv\.installe-v7" goto run

if exist ".venv\Scripts\python.exe" goto deps

call :findpy
if not defined PYCMD goto nopython

:havepy
echo Premiere utilisation : installation de MusicSorter (1 a 2 minutes)...
%PYCMD% -m venv .venv
if errorlevel 1 goto errvenv

:deps
set "VPY=.venv\Scripts\python.exe"
set "LOG=%~dp0installation.log"
echo Installation des composants, patiente (1 a 2 minutes)...
echo === %date% %time% === > "%LOG%"
findstr /v /i "pywebview imageio" requirements.txt > "%TEMP%\musicsorter-req.txt"
"%VPY%" -m pip install --disable-pip-version-check --prefer-binary -r "%TEMP%\musicsorter-req.txt" >> "%LOG%" 2>&1
if errorlevel 1 goto pipfail

:extras
rem Composants facultatifs : MusicSorter marche aussi sans eux
echo Fenetre de l'application (facultatif)...
"%VPY%" -m pip install --disable-pip-version-check --prefer-binary "pywebview>=5.3" >> "%LOG%" 2>&1
if errorlevel 1 echo   Non installee : MusicSorter s'ouvrira dans une fenetre Edge, c'est pareil.
echo Conversion des videos en MP3 (facultatif, environ 40 Mo)...
"%VPY%" -m pip install --disable-pip-version-check --prefer-binary "imageio-ffmpeg>=0.5" >> "%LOG%" 2>&1
if errorlevel 1 echo   Non installe : la conversion en MP3 ne sera pas disponible.
echo ok> ".venv\.installe-v7"

:run
start "" ".venv\Scripts\pythonw.exe" "%~dp0musicsorter.py"
exit /b 0

:pipfail
rem Les composants de la version precedente suffisent : on demarre quand meme
"%VPY%" -c "import mutagen, requests, PIL, numpy, soundfile" >nul 2>nul
if not errorlevel 1 goto extras

rem Internet joignable ?
"%VPY%" -c "import urllib.request; urllib.request.urlopen('https://pypi.org/simple/pip/', timeout=15)" >nul 2>nul
if errorlevel 1 goto nonet

echo.
echo L'installation a echoue, mais internet fonctionne. Voici la fin du detail :
echo ------------------------------------------------------------------
powershell -NoProfile -Command "Get-Content -Tail 15 -LiteralPath '%LOG%'"
echo ------------------------------------------------------------------
echo Le detail complet est dans le fichier installation.log (dans ce dossier).
echo.
echo A essayer :
echo  1. Ferme MusicSorter s'il est ouvert, supprime le dossier .venv puis relance ce fichier.
echo  2. Si le detail parle de "build", "wheel" ou "Visual C++" : ta version de Python est
echo     trop recente pour un composant. Installe Python 3.12 ou 3.13 (python.org), supprime
echo     le dossier .venv et relance ce fichier.
echo  3. Sinon, envoie le contenu de installation.log.
echo.
pause
exit /b 1

:nonet
echo.
echo Python n'arrive pas a joindre pypi.org (le site d'ou viennent les composants).
echo  - Verifie que le PC est bien connecte a internet.
echo  - Un antivirus, un pare-feu ou un VPN peut bloquer Python : autorise-le, ou
echo    desactive l'analyse HTTPS / le VPN le temps de l'installation.
echo  - Sur un reseau d'ecole ou d'entreprise (souvent filtre) : essaie avec un autre
echo    reseau, par exemple le partage de connexion de ton telephone.
echo Puis relance ce fichier. Detail dans installation.log (dans ce dossier).
echo.
pause
exit /b 1

:errvenv
echo.
echo Impossible de preparer Python dans ce dossier.
echo Si Python vient du Microsoft Store, installe plutot celui de https://www.python.org/downloads/
echo (coche "Add python.exe to PATH"), supprime le dossier .venv puis relance ce fichier.
echo.
pause
exit /b 1

rem ------------------------------------------------------------------
rem Cherche un VRAI Python (le raccourci "python" de Windows qui ouvre le
rem Microsoft Store n'en est pas un : on verifie qu'il s'execute vraiment)
:findpy
set "PYCMD="
py -3 -c "import sys" >nul 2>nul && set "PYCMD=py -3"
if defined PYCMD exit /b 0
python -c "import sys" >nul 2>nul && set "PYCMD=python"
if defined PYCMD exit /b 0
for %%V in (313 312 311 314 310 39) do (
    if not defined PYCMD if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set PYCMD="%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
    if not defined PYCMD if exist "%ProgramFiles%\Python%%V\python.exe" set PYCMD="%ProgramFiles%\Python%%V\python.exe"
)
exit /b 0

:nopython
echo.
echo Python n'est pas installe sur ce PC. MusicSorter en a besoin pour fonctionner.
echo (Le raccourci "python" de Windows qui renvoie vers le Microsoft Store ne compte pas.)
echo.
where winget >nul 2>nul
if errorlevel 1 goto nopython_manual
choice /c ON /n /m "L'installer automatiquement maintenant (gratuit, 2 a 3 minutes) ? [O]ui / [N]on : "
if errorlevel 2 goto nopython_manual
echo.
echo Installation de Python 3.13...
winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
if errorlevel 1 winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements
call :findpy
if defined PYCMD goto havepy
echo.
echo Si l'installation de Python a reussi : ferme cette fenetre puis relance ce fichier.
echo Sinon, installe-le depuis https://www.python.org/downloads/
echo en cochant "Add python.exe to PATH", puis relance ce fichier.
echo.
pause
exit /b 1

:nopython_manual
echo Installe-le depuis https://www.python.org/downloads/
echo en cochant "Add python.exe to PATH" pendant l'installation, puis relance ce fichier.
echo.
pause
exit /b 1
