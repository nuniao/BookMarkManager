# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：书签管理器（单文件版）。

用法：
    python -m PyInstaller --noconfirm --clean --distpath dist_onefile build_onefile.spec

产物：dist_onefile/书签管理器.exe —— 只有一个文件，可直接拷给别人。
取舍：单文件每次启动都要把 Qt 运行时解压到临时目录，
      首次启动约 5-15 秒（目录版 build_exe.spec 是秒开）。

注意：runtime_tmpdir='.' 让引导程序把运行时解压到 exe 所在目录。
      默认解压到系统 %TEMP%，而本机临时目录不可用时会直接报
      "Could not create temporary directory!" 而无法启动。
      因此这里显式改为 exe 同目录（该目录必须可写；放在 Program Files 等
      只读位置时请改用目录版）。
"""
import os

ROOT = os.path.abspath(os.getcwd())
LIBS = os.path.join(ROOT, "libs")
ICON = os.path.join(ROOT, "assets", "app.ico")
VERSION_FILE = os.path.join(ROOT, "assets", "version_info.txt")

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

DROP_BINARIES = ("opengl32sw.dll", "qt6pdf.dll", "d3dcompiler_47.dll")
kept = [b for b in a.binaries if os.path.basename(b[0]).lower() not in DROP_BINARIES]
print(f"[spec] 单文件版：排除 {len(a.binaries) - len(kept)} 个无关二进制")

exe = EXE(
    pyz,
    a.scripts,
    kept,
    a.datas,
    [],
    name="书签管理器_单文件",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=".",
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON if os.path.exists(ICON) else None,
    version=VERSION_FILE if os.path.exists(VERSION_FILE) else None,
)
