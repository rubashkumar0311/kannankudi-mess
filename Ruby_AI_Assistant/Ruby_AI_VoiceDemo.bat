@echo off
chcp 65001 >nul
title Ruby AI - Voice Demo (Tamil / Tanglish)
cd /d "%~dp0"
echo.
echo  ============================================
echo   RUBY AI - CLONE VOICE DEMO
echo   (3 sample pesum - kelunga, appuram close aagum)
echo  ============================================
echo.
python -X utf8 -c "import ruby_assistant as ra; ra.warm_up_voice(); [ra.speak(t) for t in ['Vanakkam Rubash. Naan Ruby AI. Innaiku market nalla irukku bro.', 'Strategy B la 10,000 rupees profit. P&L plus 1,289.66. Win rate 60 percent.', 'Rubash, indha file delete panna porom. Confirm panreengala? Yes or No.']]"
echo.
echo  ============================================
echo   Demo mudinjachu. Voice okay-va? Illa-na
echo   logs\ruby_voice_debug.log check pannunga.
echo  ============================================
pause
