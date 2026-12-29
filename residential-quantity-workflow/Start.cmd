@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" (
 echo 未找到本机配套运行环境，请联系交付人员核对依赖。
 pause
 exit /b 1
)
"%PY%" -B -X utf8 app\trial_app.py
if errorlevel 1 (
 pause
 exit /b 1
)
