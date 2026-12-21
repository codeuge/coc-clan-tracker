@echo off
rem Uno snapshot + report aggiornato. Pensato per l'Utilita di pianificazione di Windows.
cd /d "%~dp0"
if not exist data mkdir data
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -m coc_tracker snapshot --report report.html >> data\snapshot.log 2>&1
