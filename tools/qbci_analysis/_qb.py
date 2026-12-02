import sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
p = Path(r"C:\Users\Cedar\AppData\Local\Sogou\SogouExplorer\User Data\Default\Bookmarks_01")
raw = p.read_bytes()
print("文件大小:", len(raw), "字节")
print("头部 16 字节:", raw[:16])
print("头 6 字节是否 QBCI01:", raw[:6] == b"QBCI01")
print("第 7 字节起 32 字节 hex:", raw[6:38].hex(" "))
print("第 7 字节起 32 字节 ASCII:", "".join(chr(b) if 32 <= b < 127 else "." for b in raw[6:38]))
# 猜测：QBCI01 之后可能是 hex 字符串编码的密钥/IV
tail = raw[6:]
hexchars = set(b"0123456789abcdefABCDEF")
first_non_hex = next((i for i, b in enumerate(tail) if b not in hexchars), None)
print("从第 7 字节起连续 hex 字符数:", first_non_hex if first_non_hex is not None else len(tail))
print("全部是否为 hex 字符:", all(b in hexchars for b in tail))
print("总长是否为奇数:", len(tail) % 2 == 1)
# 分组统计：是否为 16 字节对齐
print("(len-6) % 16 =", (len(raw) - 6) % 16, " (len-6) % 8 =", (len(raw) - 6) % 8)
