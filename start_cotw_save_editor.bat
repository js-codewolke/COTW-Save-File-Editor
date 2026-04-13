@echo off
setlocal
cd /d "%~dp0cotw_editor_gui"

echo [COTW Editor] Pruefe Node-Abhaengigkeiten ...
call npm install --include=dev
if errorlevel 1 goto :error

echo [COTW Editor] Starte lokalen Browser-Editor ...
call npm start
if errorlevel 1 goto :error
goto :eof

:error
echo.
echo [COTW Editor] Start fehlgeschlagen.
pause
exit /b 1
