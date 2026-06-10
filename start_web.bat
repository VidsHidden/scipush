@echo off
cd /d "%~dp0"
echo Starting Open Literature Push...
echo URL: http://127.0.0.1:5000
echo.
echo Keep this window open while using the website.
echo Press Ctrl+C to stop.
echo.
python app.py
pause

