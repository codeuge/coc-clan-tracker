@echo off
rem Avvia l'interfaccia web del tracker e apre il browser.
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -m coc_tracker serve --open %*
