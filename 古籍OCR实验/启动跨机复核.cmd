@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -B -S -X utf8 "逐页校对\serve.py" --portable
) else (
  py -3 -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
  if not errorlevel 1 (
    py -3 -B -S -X utf8 "逐页校对\serve.py" --portable
  ) else (
    python -c "import sys;sys.exit(sys.version_info[:2] < (3,9))" >nul 2>&1
    if errorlevel 1 (
      echo 请安装 Python 3.9 或更新版本，安装时勾选加入 PATH，再双击此文件。
      pause
      exit /b 1
    )
    python -B -S -X utf8 "逐页校对\serve.py" --portable
  )
)
if errorlevel 1 pause
