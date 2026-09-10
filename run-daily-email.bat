@echo off
setlocal

REM ============================================
REM Daglig aktiebevakning med e-postrapport
REM Kors efter borsens stangning (17:30)
REM ============================================

set LOGFILE=C:\Users\josef\Privat\projekt\claude-smallcap-se\logs\daily-runs.log

REM Logga start
echo [%date% %time%] ========== START ========== >> "%LOGFILE%"

cd /d C:\Users\josef\Privat\projekt\claude-smallcap-se

REM Aktivera virtuell miljo om den finns
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
    echo [%date% %time%] Aktiverade venv >> "%LOGFILE%"
)

REM Kor smart daglig rapport med e-post
echo [%date% %time%] Startar python... >> "%LOGFILE%"
python -m app.main smart --email >> "%LOGFILE%" 2>&1

if %ERRORLEVEL% NEQ 0 (
    echo [%date% %time%] ERROR: Exit code %ERRORLEVEL% >> "%LOGFILE%"
    exit /b %ERRORLEVEL%
) else (
    echo [%date% %time%] SUCCESS - Rapport skickad >> "%LOGFILE%"
)

echo [%date% %time%] ========== SLUT ========== >> "%LOGFILE%"
echo. >> "%LOGFILE%"

endlocal
