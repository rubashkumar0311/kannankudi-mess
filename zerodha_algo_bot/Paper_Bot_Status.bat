@echo off
title Zerodha Paper Bot - Status
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0bot_status.ps1"
echo.
pause >nul
