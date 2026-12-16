@echo off
chcp 65001 >nul
setlocal
pushd "%~dp0..\..\..\" || exit /b 1
set "openFlag=--open"
if /I "%~1"=="--no-open" set "openFlag="
"..\.venv\Scripts\python.exe" -X utf8 "差异核验.py" %openFlag%
if errorlevel 1 (
  if defined openFlag pause
  popd
  exit /b 1
)
popd
