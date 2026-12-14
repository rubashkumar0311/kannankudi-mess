@echo off
chcp 65001 >nul
title Ruby AI - Self Test
cd /d "%~dp0"
echo.
echo  ============================================================
echo   RUBY AI SELF TEST  (voice + Tamil + full loop)
echo   Ithu 1-2 nimisham edukum. Ellame PASS-a varanum.
echo  ============================================================
echo.
python -X utf8 tools\selftest_voice.py
set VOICE_RESULT=%ERRORLEVEL%
echo.
echo  ------------------------------------------------------------
echo.
python -X utf8 tools\selftest_voice_loop.py
set LOOP_RESULT=%ERRORLEVEL%
echo.
echo  ============================================================
if "%VOICE_RESULT%%LOOP_RESULT%"=="00" (
  echo   RESULT: ELLAME PASS  - Ruby AI ready!
) else (
  echo   RESULT: FAIL irukku - mela paakunga. Log:
  echo   logs\selftest_voice_last.log
  echo   logs\selftest_loop_last.log
)
echo  ============================================================
echo.
pause
