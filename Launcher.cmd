@echo off
rem Unreal Championship PC launcher: first-time setup from your disc image, settings, and Play.
set "PY=%~dp0build\venv\Scripts\pythonw.exe"
if not exist "%PY%" set "PY=pythonw"
start "" "%PY%" "%~dp0tools\launcher\uc_launcher.py"
