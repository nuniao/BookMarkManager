# -*- coding: utf-8 -*-
"""校验 release 目录里 zip 的完整性。"""
import sys
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
targets = sorted((ROOT / "release").glob("*.zip"))
if not targets:
    print("release 目录里没有 zip")
    raise SystemExit(1)
for path in targets:
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        names = zf.namelist()
        has_exe = any(n.endswith(("书签管理器.exe", "书签管理器_单文件.exe")) for n in names)
        biggest = max((i.file_size for i in zf.infolist()), default=0)
    print(f"  {path.name}")
    print(f"    条目 {len(names)} 个，破损项：{bad or '无'}，含 exe：{has_exe}，"
          f"最大单文件 {biggest / 1048576:.1f} MB")
    if bad or not has_exe:
        raise SystemExit(f"压缩包异常：{path.name}")
print("  全部压缩包校验通过")
