@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
echo NEM MMS Assistant
echo.
echo Open http://127.0.0.1:8765/ in your browser.
echo Keep this window open while testing.
echo.
C:\Python314\python.exe run_web_server.py
