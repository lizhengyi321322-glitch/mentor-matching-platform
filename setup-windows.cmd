@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo 研路 - Windows 服务器内部验证
echo 本程序仅监听服务器本机，不开放公网端口，不修改防火墙。
echo.
powershell.exe -NoProfile -File "%~dp0scripts\install_windows_python.ps1"
if errorlevel 1 goto fail
if not exist ".venv\Scripts\python.exe" (
    ".runtime\python.exe" -m venv .venv
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
if not exist ".env" (
    ".venv\Scripts\python.exe" scripts\configure_demo.py --local
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" scripts\provision_public_logins.py
if errorlevel 1 goto fail
echo.
echo 请在服务器浏览器打开 http://127.0.0.1:3001
echo 访问口令保存在 instance\deployment-access.txt，仅限你本人查看。
echo 此窗口需要保持打开；按 Ctrl+C 停止演示。
start "" "http://127.0.0.1:3001/demo/access/"
".venv\Scripts\python.exe" scripts\run_private_demo.py
if errorlevel 1 goto fail
goto end
:fail
echo.
echo 安装或启动失败。请将本窗口的错误信息截图，不要截取访问口令。
:end
echo.
echo 按任意键关闭此窗口。
pause >nul
endlocal
