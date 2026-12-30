@echo off
chcp 65001 >nul
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" -B -X utf8 "逐页校对\serve.py"
if errorlevel 1 pause
