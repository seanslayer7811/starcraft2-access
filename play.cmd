@echo off
rem Plays a game against the A.I. with speech. This window asks for your race,
rem the A.I.'s race and difficulty and the map (Enter keeps the last answer),
rem then starts a separate StarCraft II made for Blizzard's API and joins you
rem to the game. Close the Battle.net StarCraft II first: two copies of the
rem game at once are slow. Alt+Tab back here when the game is over.
cd /d "%~dp0"
title StarCraft 2 Access - play
if not exist "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\StarCraft2 Access watcher.cmd" call "%~dp0install-autostart.cmd"
if exist "%~dp0..\hide-claude\hide_claude.cmd" call "%~dp0..\hide-claude\hide_claude.cmd"
".venv\Scripts\python.exe" src\play.py
