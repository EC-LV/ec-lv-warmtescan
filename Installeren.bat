@echo off
title EC-LV Warmtescan installeren
if not exist "%~dp0installeren.ps1" goto nietuitgepakt
if not exist "%~dp0warmtescan\__main__.py" goto nietuitgepakt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0installeren.ps1"
exit /b %errorlevel%

:nietuitgepakt
echo.
echo De zip is nog niet uitgepakt.
echo Sluit dit venster, klik met rechts op de zip, kies "Alles uitpakken..."
echo en start daarna Installeren.bat uit de uitgepakte map.
echo.
pause
exit /b 1
