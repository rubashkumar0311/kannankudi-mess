@echo off
rem CEO agent dispatcher - scheduled tasks ithai call pannum.
rem Usage: ceo_agent.bat morning|midday|close|status
cd /d "%~dp0"
if not exist "logs" mkdir "logs"
"%~dp0venv\Scripts\python.exe" -X utf8 "%~dp0ceo_agent.py" %* >> "%~dp0logs\ceo_console.log" 2>&1
exit /b %errorlevel%
