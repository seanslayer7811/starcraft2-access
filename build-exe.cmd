@echo off
rem Builds "StarCraft2 Access.exe" (PyInstaller, one file) and puts it in the
rem project's build folder and your Downloads folder. It is the whole mod: it
rem waits for the game, reads the menus, and in a match of the official game
rem gives the gameplay keys (scanner, status keys) from the game's memory.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install -q pyinstaller
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --name "StarCraft2 Access" ^
  --paths src --distpath build\dist --workpath build\work --specpath build ^
  --add-data "%~dp0data\ui_strings.json;data" --add-data "%~dp0data\fingerprints;data\fingerprints" ^
  --add-data "%~dp0data\models.json;data" --add-data "%~dp0data\mapinfo.json;data" --add-data "%~dp0data\buttons.json;data" --hidden-import numpy ^
  --add-data "%~dp0nvda\nvdaControllerClient.dll;nvda" ^
  --collect-submodules s2clientprotocol --hidden-import comtypes.client --hidden-import mpyq ^
  --hidden-import websocket src\launcher.py
if errorlevel 1 exit /b 1
copy /y "build\dist\StarCraft2 Access.exe" "build\StarCraft2 Access.exe"
copy /y "build\dist\StarCraft2 Access.exe" "%USERPROFILE%\Downloads\StarCraft2 Access.exe"
