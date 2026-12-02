# -*- coding: utf-8 -*-
"""分析 QBCI01 加密书签（搜狗/QQ 同源格式）。

结构假设：
    b"QBCI01" + 32 个 hex 字符（=16 字节密钥或 IV）+ 其余为 hex 编码的密文

本脚本做纯离线结构分析 + 多种算法/密钥组合尝试，成功即打印明文 JSON 片段。
不写入任何文件。
"""
from __future__ import annotations

import binascii
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

SRC = Path(r"C:\Users\Cedar\AppData\Local\Sogou\SogouExplorer\User Data\Default\Bookmarks_01")
raw = SRC.read_bytes()
magic, head, body = raw[:6], raw[6:38], raw[38:]
print("=" * 72)
print(f"文件: {SRC.name}  总长 {len(raw)}")
print(f"魔数: {magic!r}")
print(f"第 2 段（32 字符）: {head.decode('ascii', 'replace')}")
print(f"剩余段: {len(body)} 字节  末尾 8 字节: {body[-8:]!r}")
print(f"剩余段是否全为 hex 字符: {all(b in b'0123456789abcdefABCDEF' for b in body)}")

hexchars = set(b"0123456789abcdefABCDEF")
run = 0
for b in body:
    if b in hexchars:
        run += 1
    else:
        break
print(f"body 里连续 hex 字符数: {run}  (body 总长 {len(body)})")
print(f"若按 hex 解码: {run // 2} 字节密文 + 尾部 {len(body) - run} 字节")

cipher = binascii.unhexlify(body[:run - (run % 2)])
print(f"密文长度: {len(cipher)} 字节")
print(f"密文前 32 字节: {cipher[:32].hex(' ')}")

key_ascii = head                      # 32 字节 ASCII（当作密钥字符串）
try:
    key_raw = binascii.unhexlify(head)   # 16 字节
except binascii.Error:
    key_raw = b""
print(f"密钥候选: ascii {len(key_ascii)} 字节 / unhex {len(key_raw)} 字节")

# 明文长度预期：Chromium 书签 JSON 头部固定片段
PLAINTEXT_HEADS = [
    b'{"checksum":"","roots":',
    b'{"checksum": "", "roots": ',
    b'{"roots":',
    b'{"checksum":"",',
]


def report(name: str, data: bytes) -> bool:
    """输出尝试结果；命中合法 JSON 返回 True。"""
    ok = False
    try:
        text = data.decode("utf-8")
        if text.lstrip().startswith("{"):
            obj = json.loads(text)
            if isinstance(obj, dict) and "roots" in obj:
                ok = True
    except (UnicodeDecodeError, ValueError):
        pass
    mark = "★★★ 命中" if ok else ""
    plain = "".join(chr(b) if 32 <= b < 127 else "." for b in data[:64])
    print(f"  [{name:34s}] {plain} {mark}")
    return ok


print("\n" + "=" * 72)
print("尝试 1：密文本身就是明文（hex 未解码 / 解码后）")
report("body 原始", body)
report("body hex 解码", cipher)

print("\n尝试 2：单字节异或（用已知明文头反推密钥）")
for head_txt in PLAINTEXT_HEADS:
    if len(cipher) >= len(head_txt):
        k = cipher[0] ^ head_txt[0]
        report(f"xor key=0x{k:02x} (对 {head_txt[:12]!r})", bytes(b ^ k for b in cipher))

print("\n尝试 3：重复密钥异或（密钥 = head 的 ascii 或 unhex）")
for label, key in (("ascii", key_ascii), ("unhex", key_raw)):
    if key:
        out = bytes(cipher[i] ^ key[i % len(key)] for i in range(len(cipher)))
        report(f"xor 重复密钥({label})", out)

print("\n尝试 4：滚动密钥异或（密文与明文头异或得到密钥流的前若干字节）")
for head_txt in PLAINTEXT_HEADS:
    n = min(len(head_txt), len(cipher))
    ks = bytes(cipher[i] ^ head_txt[i] for i in range(n))
    print(f"  由 {head_txt[:12]!r} 推出的密钥流前 {n} 字节: {ks.hex(' ')}")

print("\n尝试 5：密文再按 hex 解一层")
report("二次 hex 解码", binascii.unhexlify(cipher.hex().encode()) if len(cipher) % 1 == 0 else b"")

print("\n尝试 6：把 head 当 IV，用常见流密码（RC4）解密")
def rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 0xFF
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        out.append(byte ^ s[(s[i] + s[j]) & 0xFF])
    return bytes(out)


for label, key in (("ascii", key_ascii), ("unhex", key_raw),
                   ("magic+ascii", magic + key_ascii)):
    if key:
        report(f"RC4 key={label}", rc4(key, cipher))
