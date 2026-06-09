@echo off
setlocal
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
echo Starting NEM MMS Assistant on http://127.0.0.1:8765/
start "NEM MMS Assistant Server" /min C:\Python314\python.exe run_web_server.py
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8765/
echo.
echo If the browser says the site cannot be reached, wait 5 seconds and refresh.
echo Leave the small server window running while you test.
pause
