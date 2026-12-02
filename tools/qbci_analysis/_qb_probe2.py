# -*- coding: utf-8 -*-
"""检查 Bookmarks_01 头部/尾部结构，寻找内嵌元数据、版本号、可能的密钥材料。"""
import sys
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
base=Path(r"C:/Users/Cedar/AppData/Local/Sogou/SogouExplorer/User Data")

for rel in ["Default/Bookmarks_01", "Default/8b3bc60c69051962/Bookmarks_01"]:
    raw=(base/rel).read_bytes()
    print(f"=== {rel} ({len(raw)}B) ===")
    print("  头48B(hex):", raw[:48].hex())
    print("  头48B(ascii):", raw[:48])
    print("  尾32B(hex):", raw[-32:].hex())
    print("  尾32B(ascii):", raw[-32:])
    # QBCI01 后面的 hex 段是否有分隔符/换行
    seg = raw[38:-1]
    print("  hex段长度:", len(seg), "是否纯hex:", all(c in b'0123456789abcdefABCDEF' for c in seg))
    print()
