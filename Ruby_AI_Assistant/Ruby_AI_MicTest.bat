@echo off
chcp 65001 >nul
title Ruby AI - Mic Test
cd /d "%~dp0"
echo ============================================
echo   RUBY AI - MIC TEST
echo   Mic devices list + 6 second recording
echo ============================================
python -X utf8 ruby_assistant.py --once "mic test"
echo.
echo Test mudinjachu. Result-ah screenshot eduthu vachikonga.
pause >nul
