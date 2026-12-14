@echo off
chcp 65001 >nul
title Ruby AI Assistant - Voice/Text Console
cd /d "%~dp0"
echo ============================================
echo   RUBY AI - starting... (Tanglish mode ON)
echo ============================================
python -X utf8 ruby_assistant.py
echo.
echo Ruby AI closed. Close panna Enter adikunga...
pause >nul
