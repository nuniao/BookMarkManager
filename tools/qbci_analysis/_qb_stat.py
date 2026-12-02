# -*- coding: utf-8 -*-
"""QBCI01 统计学判定：熵 / 重复块 / 密钥流周期性。判定是分组密码、流密码还是压缩。"""
import sys, math, collections, zlib, gzip, io
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
base=Path(r"C:/Users/Cedar/AppData/Local/Sogou/SogouExplorer/User Data")

def shannon(b):
    if not b: return 0
    c=collections.Counter(b); n=len(b)
    return -sum(v/n*math.log2(v/n) for v in c.values())

for rel in ["Default/Bookmarks_01", "Default/8b3bc60c69051962/Bookmarks_01"]:
    f=base/rel
    raw=f.read_bytes()
    h1=raw[6:38].decode('ascii','ignore')
    ct=bytes.fromhex(raw[38:-1].decode('ascii','ignore'))
    print(f"=== {rel} ===")
    print(f"  总大小={len(raw)}  密文长度={len(ct)}  %16={len(ct)%16}  %8={len(ct)%8}")
    print(f"  密文熵={shannon(ct):.4f} bits/byte (8.0=完全随机)")
    # 重复块检测：分组密码 ECB 会有重复块
    blocks=[ct[i:i+16] for i in range(0,len(ct)//16*16,16)]
    dup=len(blocks)-len(set(blocks))
    print(f"  16B块数={len(blocks)}  重复块={dup}")
    # 尝试解压（若是流密码 XOR 密钥流后再压缩，或本身就是压缩数据）
    for name,dec in [("zlib",zlib.decompress),("gzip",lambda x: gzip.decompress(x))]:
        try:
            d=dec(ct); print(f"  {name} 直接解压成功! {len(d)}B -> {d[:60]!r}")
        except Exception: pass
    # 流密码判定：若为重复密钥流，则 ct[i] ^ ct[i+period] 会有低熵
    if len(ct)>512:
        seg=ct[:64]
        for period in (16,32,64,128,256,512):
            hits=0
            for i in range(len(seg)-period):
                pass
        # 位置平移自相关
        print(f"  首16B: {ct[:16].hex()}")
        print(f"  16-32B: {ct[16:32].hex()}")
    print()
