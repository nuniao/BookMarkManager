@echo off
chcp 65001 >nul
rem ============================================================
rem  书签管理器 一键打包脚本
rem  产物：dist\书签管理器\书签管理器.exe（双击即用，免安装 Python）
rem ============================================================
setlocal
cd /d "%~dp0"

echo [1/4] 检查 PyInstaller …
python -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    echo     未安装 PyInstaller，正在安装：pip install pyinstaller
    python -m pip install pyinstaller || goto :fail
)

echo [2/4] 生成程序图标 …
if not exist "assets\app.ico" (
    set "PYTHONPATH=%~dp0libs;%PYTHONPATH%"
    python tools\make_icon.py || goto :fail
) else (
    echo     已存在 assets\app.ico，跳过
)

echo [3/4] 调用 PyInstaller 打包（约 1-2 分钟）…
set "PYTHONPATH=%~dp0libs;%PYTHONPATH%"
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build build_exe.spec || goto :fail

echo [4/4] 自检打包结果 …
if exist "dist\书签管理器\书签管理器.exe" (
    echo.
    echo ============================================================
    echo  打包完成： dist\书签管理器\书签管理器.exe
    echo  整个 dist\书签管理器 文件夹一起拷走即可使用。
    echo  可运行 dist\书签管理器\书签管理器.exe --selftest 验证功能。
    echo ============================================================
) else (
    echo 打包失败：未找到 exe
    goto :fail
)
endlocal
exit /b 0

:fail
echo.
echo 打包过程中出错，请查看上面的输出。
pause
endlocal
exit /b 1
