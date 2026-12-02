# -*- coding: utf-8 -*-
"""把打包产物压成便于分发的 zip（不依赖临时目录，直接写工作区）。

用法: python tools/make_release.py
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "release"


def zip_dir(src: Path, zip_path: Path, arc_prefix: str) -> int:
    """把整个目录压进 zip，返回文件数。"""
    count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(src.rglob("*")):
            if path.is_file():
                zf.write(path, arcname=f"{arc_prefix}/{path.relative_to(src).as_posix()}")
                count += 1
    return count


def zip_file(src: Path, zip_path: Path) -> int:
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(src, arcname=src.name)
    return 1


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, int, float]] = []

    dist_dir = ROOT / "dist" / "书签管理器"
    if (dist_dir / "书签管理器.exe").exists():
        target = OUT_DIR / "书签管理器_v1.1.1_Build20261202_目录版.zip"
        n = zip_dir(dist_dir, target, "书签管理器")
        results.append((target.name, n, target.stat().st_size / 1048576))
    else:
        print("跳过目录版：dist\\书签管理器\\书签管理器.exe 不存在，请先打包")

    one = ROOT / "dist_onefile" / "书签管理器_单文件.exe"
    if one.exists():
        target = OUT_DIR / "书签管理器_v1.1.1_Build20261202_单文件版.zip"
        n = zip_file(one, target)
        results.append((target.name, n, target.stat().st_size / 1048576))
    else:
        print("跳过单文件版：dist_onefile\\书签管理器_单文件.exe 不存在")

    readme = ROOT / "README.md"
    if readme.exists():
        target = OUT_DIR / "使用说明.md"
        target.write_text(readme.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"已复制说明文档 -> {target.name}")

    print()
    for name, n, mb in results:
        print(f"  {name}  （{n} 个条目，{mb:.1f} MB）")
    if not results:
        return 1
    print(f"\n分发文件都在：{OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
