# -*- coding: utf-8 -*-
"""界面图标加载：把 assets/ 下的图标资源包装成 QIcon。

图标统一由 tools/ 下的生成脚本产出：
  assets/icons/          按钮矢量图标（scan / import / export / backup / pin / moon / sun / add）
  assets/controls/       单选 / 复选控件图形
  assets/app.ico         程序图标（任务栏 / 窗口 / exe）
  assets/icon_*.png      程序图标各尺寸 PNG
"""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtCore import QRectF


def _assets_dir() -> Path:
    """资源目录：打包后是解包目录 _MEIPASS，源码运行时是项目根下的 assets。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


ASSETS = _assets_dir()


def asset_path(*parts: str) -> Path:
    return ASSETS.joinpath(*parts)


def icon(name: str, folder: str = "icons") -> QIcon:
    """按名称取图标。

    依次尝试 name.svg、name-normal.svg，都找不到则返回空 QIcon（调用方降级）。
    """
    for candidate in (f"{name}.svg", f"{name}-normal.svg"):
        path = ASSETS / folder / candidate
        if path.exists():
            return QIcon(str(path))
    return QIcon()


def icon_hover(name: str, folder: str = "icons") -> QIcon:
    """取图标的悬停（强调色）版本。"""
    path = ASSETS / folder / f"{name}-hover.svg"
    return QIcon(str(path)) if path.exists() else icon(name, folder)


def titlebar_icons() -> dict[str, QIcon]:
    """标题栏按钮图标集合（重新扫描 / 导入 / 导出 / 备份）。"""
    return {name: icon(name) for name in ("scan", "import", "export", "backup")}


def app_icon() -> QIcon:
    """程序图标（任务栏 / 窗口 / 对话框统一用这个）。

    app.ico 内含 16/24/32/48/64/128/256 多个尺寸，Qt 能直接读出全部尺寸；
    若 ico 缺失，退回用 256px PNG 缩放补齐常用尺寸。
    """
    ico = ASSETS / "app.ico"
    if ico.exists():
        icon = QIcon(str(ico))
        if not icon.isNull():
            return icon
    png = ASSETS / "icon_256.png"
    icon = QIcon()
    if png.exists():
        base = QPixmap(str(png))
        for size in (16, 20, 24, 32, 48, 64, 128, 256):
            icon.addPixmap(base.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))
    return icon


def set_taskbar_app_id(app_id: str = "DSH.BookmarkManager") -> bool:
    """让 Windows 任务栏把本程序当成独立应用（否则会归到 python.exe 用它的图标）。

    只能在进程启动后、创建窗口前调用。
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except Exception:  # noqa: BLE001
        return False
