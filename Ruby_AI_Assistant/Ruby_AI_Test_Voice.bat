@echo off
title Ruby AI - Test Your Cloned Voice
cd /d "%~dp0"
echo ============================================
echo   RUBY AI - VOICE TEST
echo ============================================
echo.
if not exist "voice_samples\my_voice.wav" (
  echo [X] Voice sample illa bro.
  echo     First "Ruby_AI_Record_Voice.bat" run pannunga.
  echo.
  pause
  exit /b 1
)
echo First time-a irundha model download aagum (~500MB). Konjam wait pannunga...
echo.
python ruby_voice.py --test
echo.
pause
