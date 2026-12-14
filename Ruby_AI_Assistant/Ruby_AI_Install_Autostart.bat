@echo off
title Ruby AI - Install Auto-Start at Windows Login
cd /d "%~dp0"
echo Ruby AI-ah Windows login-la automatic-a start aaga set panren...
schtasks /Create /SC ONLOGON /TN "RubyAI_24x7" /TR "\"%~dp0Ruby_AI_24x7_Watchdog.bat\"" /RL LIMITED /F
if %errorlevel%==0 (
  echo.
  echo Done! Login pannum pothu Ruby AI automatic-a start aagum.
) else (
  echo.
  echo Set panna mudiyala. Ithu manual-a run pannunga: Ruby_AI_24x7_Watchdog.bat
)
echo.
pause
