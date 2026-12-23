@echo off
rem Starts the spirit and opens its setup page. Leave this window open.
rem Options: --local --cloud1 --cloud2 --no-browser
set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Programs\Ollama;%PATH%"
start "" /min ollama serve >nul 2>&1
cd /d "%~dp0spirit"
uv run server.py %*
pause
