@echo off
rem Starts StarCraft2 Access (the menu reader), and StarCraft II through
rem Battle.net if the game is not running yet. Running StarCraft II.exe
rem directly makes the game close again, so Battle.net does the launch.
rem Ctrl+Shift+Q in the game turns the reader off.
cd /d "%~dp0"
rem Make sure the watcher that starts the mod with the game is installed.
if not exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\StarCraft2 Access watcher.cmd" call "%~dp0install-autostart.cmd"
tasklist /FI "IMAGENAME eq SC2_x64.exe" | find /I "SC2_x64.exe" >nul
if errorlevel 1 (
    if exist "%ProgramFiles(x86)%\Battle.net\Battle.net.exe" (
        start "" "%ProgramFiles(x86)%\Battle.net\Battle.net.exe" --exec="launch S2"
    ) else (
        echo Battle.net was not found. Start StarCraft II from Battle.net yourself.
    )
)
rem Hide Claude's window while the game is in front, so it cannot cover what
rem the mod clicks (it runs once; a second start does nothing).
if exist "%~dp0..\hide-claude\hide_claude.cmd" call "%~dp0..\hide-claude\hide_claude.cmd"
start "" /b ".venv\Scripts\pythonw.exe" src\menus.py
