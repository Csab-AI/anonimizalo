@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if not exist ".telepitve" (
  echo Elso inditas: a szukseges csomagok telepitese ^(egyszer, par perc^)...
  %PY% -m pip install --user -r requirements.txt
  if errorlevel 1 (
    echo HIBA a telepitesnel. Ellenorizd, hogy a Python 3.10+ telepitve van.
    pause
    exit /b 1
  )
  echo ok> .telepitve
)
echo Anonimizalo indul... a bongeszo magatol megnyilik: http://127.0.0.1:8765
%PY% app.py
pause
