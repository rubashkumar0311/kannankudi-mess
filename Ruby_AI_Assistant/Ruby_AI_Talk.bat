@echo off
chcp 65001 >nul
title Ruby AI - Talk (mic ON)
cd /d "%~dp0"
echo ============================================
echo   RUBY AI - VOICE MODE
echo   Beep sound kettadhum pesunga
echo   'mic test'  = mic check
echo   'voice off' = typing mode
echo   'exit'      = close
echo ============================================
python -X utf8 ruby_assistant.py --voice
echo.
echo Ruby AI closed. Close panna Enter adikunga...
pause >nul
