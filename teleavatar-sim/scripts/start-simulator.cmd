@echo off
setlocal
set "PROJECT=%~dp0.."
uv run "%~dp0build_scene.py" "%PROJECT%" "%PROJECT%\outputs\scene.xml"
if errorlevel 1 exit /b 1
uv run "%~dp0view_scene.py" "%PROJECT%\outputs\scene.xml"
