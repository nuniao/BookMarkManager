# -*- coding: utf-8 -*-
"""加密书签诊断工具：对任意书签文件尝试所有已知解密方式并输出报告。

用法：
    python tools/diagnose_secure.py "<书签文件路径>"
    python tools/diagnose_secure.py            # 自动扫描本机所有可疑书签文件

用途：如果某个国产内核（QQ / 搜狗 / 360 / 2345 / 猎豹…）的书签读不出来，
把本工具的输出发给开发者，就能针对性补上它的解密方式。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))

from core import browsers, secure  # noqa: E402


def diagnose_one(path: Path) -> None:
    print("=" * 74)
    print(secure.diagnose(path))
    print()


def auto_scan() -> int:
    print("正在扫描本机所有浏览器的书签文件…\n")
    hits = browsers.scan(stats=False, include_encrypted=True)
    found = 0
    for hit in hits:
        for prof in hit.profiles:
            path = prof.bookmark_file
            found += 1
            print(f"[{hit.spec.name}] {path}")
            print(f"    判定：{'疑似加密' if secure.looks_encrypted(path) else '明文'}")
            if secure.looks_encrypted(path):
                diagnose_one(path)
    if not found:
        print("未发现任何浏览器书签文件。")
    return 0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if not args:
        return auto_scan()
    for raw in args:
        path = Path(raw.strip('"'))
        if path.is_dir():
            print(f"{path} 是目录，改为在其中查找书签文件：")
            for name in ("Bookmarks", "Bookmarks.bak", "places.sqlite"):
                for cand in path.rglob(name):
                    diagnose_one(cand)
        else:
            diagnose_one(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
