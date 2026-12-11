@echo off
setlocal
cd /d "%~dp0"
title Squad Chatter installer
echo.
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\install.ps1" %*
echo.
if errorlevel 1 (
  echo Installer stopped with an error. See the messages above.
) else (
  echo Installer finished.
)
echo.
pause
endlocal
