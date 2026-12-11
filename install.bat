@echo off
REM Squad Chatter installer. Double-click Install-SquadChatter.bat. This file runs the same script.
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\install.ps1" %*
echo.
if errorlevel 1 echo Installer stopped with an error.
pause
endlocal
