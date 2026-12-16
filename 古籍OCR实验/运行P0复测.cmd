@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "openFlag=--open"
if /I "%~1"=="--no-open" set "openFlag="
"..\.venv\Scripts\python.exe" -X utf8 "多视图优化.py"
if errorlevel 1 goto failed
"..\.venv\Scripts\python.exe" -X utf8 "P0复测.py" %openFlag%
if errorlevel 1 goto failed
popd
exit /b 0
:failed
if defined openFlag pause
popd
exit /b 1
