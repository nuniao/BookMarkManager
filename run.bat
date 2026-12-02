@echo off
chcp 65001 >nul
rem ============================================================
rem  书签管理器 启动脚本（源码方式运行）
rem  优先使用工作区内的 libs 依赖（离线可用），否则用系统安装的 PyQt6
rem
rem  注意：这里直接把参数交给 python.exe，不再用 cmd 包一层。
rem  多包一层 cmd 会让 Windows 任务栏把窗口归到 cmd/python 那一组，
rem  任务栏就会显示 python 的图标而不是本程序的图标。
rem ============================================================
setlocal
cd /d "%~dp0"

if exist "libs\PyQt6" (
    set "PYTHONPATH=%~dp0libs;%PYTHONPATH%"
)

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 python，请先安装 Python 3.10+ 并加入 PATH。
    pause
    exit /b 1
)

python main.py %*
if errorlevel 1 pause
endlocal
