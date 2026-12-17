@echo off
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe" (
  start "" "%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe" "%~dp0server.py"
  exit /b
)
py -3 server.py
if errorlevel 1 pause
