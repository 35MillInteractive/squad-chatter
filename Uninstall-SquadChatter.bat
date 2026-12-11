@echo off
setlocal
cd /d "%~dp0"
title Squad Chatter uninstaller
echo.
echo  Squad Chatter uninstaller
echo  This window stays open so you can read the result.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0installer\uninstall.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo  The uninstaller stopped before it finished. Read the messages above.
) else (
  echo  Uninstaller finished.
)
echo.
pause
exit /b %RC%
