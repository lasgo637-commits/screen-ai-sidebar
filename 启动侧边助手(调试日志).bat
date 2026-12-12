@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 屏识 AI（调试模式）...
python.exe "%~dp0app.py"
if errorlevel 1 (
    echo.
    echo 程序异常退出，请查看上方日志。
    pause
)
