@echo off
title Ruby AI - Clean & Rebuild Voice
cd /d "%~dp0"
echo ============================================
echo   RUBY AI - VOICE CLEAN + REBUILD
echo ============================================
echo.
if not exist "voice_samples\my_voice.wav" (
  echo [X] Voice sample illa bro.
  echo     First "Ruby_AI_Record_Voice.bat" run pannunga.
  echo.
  pause
  exit /b 1
)
echo Ithu unga sample-ah noise-less-a clean panni, voice-ah rebuild pannum.
echo Ruby AI (daemon) run aagikondirundha mundhi adha close pannunga.
echo.
python ruby_voice.py --rebuild
echo.
pause
