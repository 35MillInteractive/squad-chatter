@echo off
setlocal
cd /d "%~dp0"
title Squad Chatter installer
echo.
echo  Squad Chatter installer
echo  This window stays open so you can read the result.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\install.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo  The installer stopped before it finished. Read the messages above.
) else (
  echo  Installer finished.
)
echo.
pause
exit /b %RC%
