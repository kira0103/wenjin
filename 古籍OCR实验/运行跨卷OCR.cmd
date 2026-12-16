@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "OPEN=--open"
if /i "%~1"=="--no-open" set "OPEN="
"..\.venv\Scripts\python.exe" -X utf8 "通用流程.py" %OPEN%
if errorlevel 1 (
  echo 更新失败，请检查上方消息。
  if defined OPEN pause
  exit /b 1
)
exit /b 0
