@echo off
rem Makes StarCraft2 Access start by itself whenever you start StarCraft II:
rem puts the watcher in your Startup folder (so it runs when you sign in to
rem Windows) and starts it now. To undo, delete
rem "StarCraft2 Access watcher.cmd" from the Startup folder.
rem Run it by double-clicking it in File Explorer (or start.cmd / play.cmd,
rem which run it once by themselves).
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\StarCraft2 Access watcher.cmd"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
    echo The mod's Python was not found in "%~dp0.venv". See README, Setup.
    exit /b 1
)
> "%STARTUP%" echo @start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0src\watch.py"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0src\watch.py"
if exist "%STARTUP%" (
    echo StarCraft2 Access will now start whenever StarCraft II starts.
) else (
    echo Could not write to the Startup folder: "%STARTUP%"
)
