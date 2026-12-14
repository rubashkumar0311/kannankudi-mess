@echo off
title Ruby AI 24/7 Watchdog - NEVER STOP
cd /d "%~dp0"
set "OLLAMA_MODELS=F:\ollama-models"
rem Background daemon-ku voice vendaam - model load panni RAM waste pannaadhu
set "RUBY_NO_SPEAK=1"
set RESTARTS=0

:loop
set /a RESTARTS+=1

rem --- Tier 4 offline brain ready-a irukkanum (illama na start pannu) ---
powershell -NoProfile -Command "try { $null = Invoke-WebRequest -Uri 'http://localhost:11434/api/tags' -TimeoutSec 5 -UseBasicParsing; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  echo [%date% %time%] Ollama server off-a irukku. Start panren...
  start "" "%LOCALAPPDATA%\Programs\Ollama\ollama app.exe"
  timeout /t 8 /nobreak >nul
)

echo [%date% %time%] Ruby AI daemon start pannren (attempt %RESTARTS%)...
python ruby_daemon.py
echo [%date% %time%] Daemon stop aayiduchu. 5 second la auto-restart...
timeout /t 5 /nobreak >nul
goto loop
