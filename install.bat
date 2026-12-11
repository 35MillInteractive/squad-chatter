@echo off
REM Squad Chatter installer.
REM This used to copy the addon with a short search. It now runs the full
REM one-click installer (Install-SquadChatter.bat): find XI Forever, refuse
REM to write while the game or the bridge is open, back up an existing
REM addon, keep config / squad sheets / story / linkshell members, add the
REM Ashita startup line, and create the desktop shortcut.
setlocal
cd /d "%~dp0"
call "%~dp0Install-SquadChatter.bat" %*
endlocal
