@echo off
title Zerodha Paper Bot - 24/7 Watchdog (auto restart)
cd /d "%~dp0"

:loop
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0bot_health.ps1"
if errorlevel 1 goto restart
rem Healthy - 60 second wait. ping use panrom, timeout-ku console venum.
ping -n 61 127.0.0.1 >nul
goto loop

:restart
echo [%date% %time%] Bot down or hung - restart panren...
start "Zerodha Paper Bot" /min "%~dp0start_paper_bot.bat"
ping -n 26 127.0.0.1 >nul
goto loop
