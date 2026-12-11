@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  if errorlevel 1 goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo.
echo 研路已启动，请打开 http://127.0.0.1:3000
.venv\Scripts\python.exe app.py
goto end
:fail
echo 启动失败，请检查 Python 3.10+ 和网络后重试。
pause
:end
