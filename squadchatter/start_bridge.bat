@echo off
setlocal
cd /d "%~dp0"
title SquadChatter bridge - leave this window open while you play
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY (
  python --version >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo  Python 3 was not found on this PC.
  echo  Install it from https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^), then run this again.
  echo.
  pause
  exit /b 1
)
echo Starting the SquadChatter bridge with: %PY%
echo.
%PY% squadchatter_bridge.py
echo.
echo The bridge stopped. Press any key to close.
pause >nul
