@echo off
title Zerodha Algo Bot - Paper Trading (CNC LONG)
cd /d "%~dp0"

if not exist "logs" mkdir "logs"

set "LOGFILE=%~dp0logs\console.log"
echo [%date% %time%] Starting ZerodhaAlgoBot... > "%LOGFILE%"

rem venv python direct-a use panrom (activate script-ah namba vendaam)
if not exist "%~dp0venv\Scripts\python.exe" (
    echo [%date% %time%] ERROR: venv python illa >> "%LOGFILE%"
    exit /b 1
)

"%~dp0venv\Scripts\python.exe" "%~dp0live_paper_bot.py" --loop >> "%LOGFILE%" 2>&1
echo [%date% %time%] Bot exited with code %errorlevel% >> "%LOGFILE%"
