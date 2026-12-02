# -*- coding: utf-8 -*-
"""校验 wheel 哈希并解包到工作区 libs/，同时把权限放宽到"用户可读写"，
避免沙箱受限令牌读不到 pip 常见的 0600 权限文件。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import zipfile

WS = r"E:\DSH\书签管理器"
CACHE = os.path.join(WS, "_dl")
LIBS = os.path.join(WS, "libs")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def relax(root: str) -> int:
    n = 0
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            p = os.path.join(base, name)
            try:
                mode = os.stat(p).st_mode
                os.chmod(p, mode | stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR
                         | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
                n += 1
            except OSError:
                pass
    return n


def main() -> int:
    with open(os.path.join(CACHE, "plan.json"), encoding="utf-8") as fh:
        plan = json.load(fh)
    os.makedirs(LIBS, exist_ok=True)
    for name, ver, fn, _url, expect in plan:
        path = os.path.join(CACHE, fn)
        if not os.path.exists(path):
            print(f"MISSING {fn}")
            return 2
        got = sha256(path)
        ok = got == expect
        print(f"{name}=={ver} sha256 {'OK' if ok else 'MISMATCH'}")
        if not ok:
            print(f"  expect {expect}\n  got    {got}")
            return 3
    for name, ver, fn, _url, _expect in plan:
        with zipfile.ZipFile(os.path.join(CACHE, fn)) as zf:
            zf.extractall(LIBS)
        print(f"extracted {fn} -> libs/")
    print(f"relaxed {relax(LIBS)} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
