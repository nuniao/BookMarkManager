# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：书签管理器（目录版 onedir）。

用法：
    python -m PyInstaller --noconfirm --clean build_exe.spec

产物：dist/书签管理器/书签管理器.exe（双击即用，无需安装 Python）
说明：PyQt6 装在工作区 libs/ 下，因此用 pathex 把 libs 加入模块搜索路径。
"""
import os
import sys

ROOT = os.path.abspath(os.getcwd())
LIBS = os.path.join(ROOT, "libs")
ICON = os.path.join(ROOT, "assets", "app.ico")
VERSION_FILE = os.path.join(ROOT, "assets", "version_info.txt")

# 程序只用到 QtCore / QtGui / QtWidgets，其余 Qt 模块不必打包，显著减小体积
EXCLUDES = [
    "PyQt6.QtQml", "PyQt6.QtQuick", "PyQt6.QtQuick3D", "PyQt6.QtQuickWidgets",
    "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets", "PyQt6.QtWebChannel",
    "PyQt6.QtMultimedia", "PyQt6.QtMultimediaWidgets", "PyQt6.QtSpatialAudio",
    "PyQt6.QtBluetooth", "PyQt6.QtNfc", "PyQt6.QtPositioning", "PyQt6.QtSensors",
    "PyQt6.QtSerialPort", "PyQt6.QtRemoteObjects", "PyQt6.QtDesigner",
    "PyQt6.QtHelp", "PyQt6.QtTest", "PyQt6.QtPdf", "PyQt6.QtPdfWidgets",
    "PyQt6.QtTextToSpeech", "PyQt6.QtCharts", "PyQt6.QtDataVisualization",
    "PyQt6.QtOpenGL", "PyQt6.QtOpenGLWidgets", "PyQt6.QtSql", "PyQt6.QtDBus",
    "PyQt6.QtXml", "PyQt6.QtStateMachine", "PyQt6.QtWebSockets",
    "PyQt6.QtAxContainer", "PyQt6.QtSvg", "PyQt6.QtSvgWidgets",
    "PyQt6.QtPrintSupport", "PyQt6.QtNetwork",
    # 常见但用不到的重型第三方库
    "tkinter", "unittest", "pydoc", "test", "distutils",
    "numpy", "pandas", "matplotlib", "PIL", "scipy",
]

a = Analysis(
    ["main.py"],
    pathex=[LIBS, ROOT],
    binaries=[],
    # 界面用到的图形资源（单选/复选 SVG、标题栏图标）必须一起打包
    datas=[(os.path.join(ROOT, "assets"), "assets")],
    hiddenimports=["core", "core.model", "core.browsers", "core.html_io",
                   "core.secure", "core.validate", "core.paths",
                   "ui", "ui.theme", "ui.dialogs"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

# 用不到的 Qt 组件：软件 OpenGL 渲染器（20MB）、PDF 模块（4.4MB）
DROP_BINARIES = ("opengl32sw.dll", "qt6pdf.dll", "d3dcompiler_47.dll")
kept_binaries = [b for b in a.binaries
                 if os.path.basename(b[0]).lower() not in DROP_BINARIES]
dropped = len(a.binaries) - len(kept_binaries)
print(f"[spec] 排除 {dropped} 个无关二进制（软件 OpenGL / PDF / D3D 编译器）")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="书签管理器",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # Qt 的 DLL 用 UPX 压容易出问题，关掉
    console=False,             # GUI 程序，不弹黑窗
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON if os.path.exists(ICON) else None,
    version=VERSION_FILE if os.path.exists(VERSION_FILE) else None,
)

coll = COLLECT(
    exe,
    kept_binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="书签管理器",
)
