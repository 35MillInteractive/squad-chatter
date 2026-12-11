@echo off
setlocal
cd /d "%~dp0"
title Squad Chatter uninstaller
echo.
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\uninstall.ps1" %*
echo.
pause
endlocal
