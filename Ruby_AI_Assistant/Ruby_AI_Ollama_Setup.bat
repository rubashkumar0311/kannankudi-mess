@echo off
title Ruby AI - Ollama Offline Model Setup
cd /d "%~dp0"
echo ============================================
echo   Ruby AI - Offline Unlimited Brain Setup
echo ============================================
echo.

rem C: drive full aagudhala models F: la store panrom (privacy/perf ellam same)
if "%OLLAMA_MODELS%"=="" set "OLLAMA_MODELS=F:\ollama-models"
if not exist "%OLLAMA_MODELS%" mkdir "%OLLAMA_MODELS%"

set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" (
  where ollama >nul 2>&1
  if %errorlevel%==0 (
    set "OLLAMA=ollama"
  ) else (
    echo [X] Ollama install aagala bro.
    echo     PowerShell-la ithu run pannunga:
    echo       irm https://ollama.com/install.ps1 ^| iex
    echo.
    pause
    exit /b 1
  )
)

echo Models folder : %OLLAMA_MODELS%
echo [1/2] Ollama version:
"%OLLAMA%" --version
echo.
echo [2/2] Model download panren: qwen2.5:1.5b  (~986 MB, first time mattum)
echo       Idhu mudinja appuram Ruby AI 100%% offline-a work aagum.
echo.
"%OLLAMA%" pull qwen2.5:1.5b

echo.
echo Installed models:
"%OLLAMA%" list
echo.
echo Done! Ippo Ruby AI automatic-a Ollama-ah backup-a use pannum.
pause
