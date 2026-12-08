@echo off
rem Starts the watcher: it starts StarCraft2 Access whenever StarCraft II starts.
rem Only one copy runs; it has no window. See src\watch.py.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0src\watch.py"
