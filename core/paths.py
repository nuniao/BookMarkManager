# -*- coding: utf-8 -*-
"""运行期路径：兼容"源码运行"和"PyInstaller 打包后运行"两种形态。

* 源码运行：程序目录 = 项目根目录；备份放在项目下的 backups/。
* exe 运行：程序目录 = exe 所在目录；备份放到 %LOCALAPPDATA%\\书签管理器\\
  （不会往 Program Files 里写文件，避免需要管理员权限）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "书签管理器"


def is_frozen() -> bool:
    """是否运行在 PyInstaller 打好的 exe 里。"""
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """程序目录：源码模式是项目根，冻结模式是 exe 所在目录。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """只读资源目录（打包后是解包临时目录 _MEIPASS）。"""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else app_dir()


def _writable(path: Path) -> bool:
    """目录是否可写（打包后放在 Program Files 时可能只读）。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def data_dir() -> Path:
    """可写的数据目录（备份等）。"""
    if not is_frozen():
        return app_dir()
    local = os.environ.get("LOCALAPPDATA") or str(Path.home())
    preferred = Path(local) / APP_NAME
    if _writable(preferred):
        return preferred
    return app_dir()


def backup_dir() -> Path:
    """备份目录。"""
    return data_dir() / "backups"
