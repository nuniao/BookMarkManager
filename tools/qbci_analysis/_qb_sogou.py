# -*- coding: utf-8 -*-
"""按 liulanqicode 逆向结论实现搜狗 AES-256 解密。

伪代码（原文）：
  A: key = copy2(getlast16(orikey))            # 32 字节 -> AES-256
  B: rk = rijndael_set_key_encrypt(key)       # 256 字节轮密钥
  C: dsi16 = rijndael_encrypt_sogou(esi16)
     for i in 0..63: dsi16 += rijndael_encrypt_sogou(dsi16)   # 迭代 64 次
     hash1024 = dsi16 + dsi16_1 + ... + dsi16_63              # 共 1024 字节
  D: buffer[i] ^= hash[i]                       # 0xCF4 字节
  E: buffer[j] ^= hash[j]                       # 额外 8 字节
  F: 按 1024 字节分段循环 C..E
关键线索：
  * esi16 = 每轮 1024 字节的最后 12 字节 + 前 4 字节(循环计数器 01 00 00 00, 02 00 00 00...)
  * AES256
"""
import sys, base64, json, ctypes, binascii
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from ctypes import wintypes

# ---------------- AES-256 单块加密（纯 Python） ----------------
SBOX = bytes.fromhex(
"637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
"b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
"09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
"d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
"cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
"e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
"ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
"e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
RC = (0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36)
def xt(a): return ((a<<1)^0x1b)&0xff if a&0x80 else a<<1
def expand256(key):
    nk=8; nr=14
    w=[list(key[4*i:4*i+4]) for i in range(nk)]
    for i in range(nk,4*(nr+1)):
        t=list(w[i-1])
        if i%nk==0:
            t=t[1:]+t[:1]; t=[SBOX[b] for b in t]; t[0]^=RC[i//nk-1]
        elif i%nk==4:
            t=[SBOX[b] for b in t]
        w.append([w[i-nk][j]^t[j] for j in range(4)])
    return w,nr
def enc_block(w,nr,blk):
    s=[blk[i]^w[i//4][i%4] for i in range(16)]
    for r in range(1,nr+1):
        s=[SBOX[b] for b in s]
        t=s[:]
        for c in range(4):
            for rr in range(4): s[4*c+rr]=t[4*((c+rr)%4)+rr]
        if r!=nr:
            for c in range(4):
                a=s[4*c:4*c+4]
                s[4*c+0]=xt(a[0])^xt(a[1])^a[1]^a[2]^a[3]
                s[4*c+1]=a[0]^xt(a[1])^xt(a[2])^a[2]^a[3]
                s[4*c+2]=a[0]^a[1]^xt(a[2])^xt(a[3])^a[3]
                s[4*c+3]=xt(a[0])^a[0]^a[1]^a[2]^xt(a[3])
        s=[s[i]^w[4*r+i//4][i%4] for i in range(16)]
    return bytes(s)

# ---------------- DPAPI ----------------
class BLOB(ctypes.Structure):
    _fields_=[("cbData",wintypes.DWORD),("pbData",ctypes.POINTER(ctypes.c_char))]
def unprotect(blob):
    buf=ctypes.create_string_buffer(blob,len(blob))
    pin=BLOB(len(blob),ctypes.cast(buf,ctypes.POINTER(ctypes.c_char))); pout=BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(pin),None,None,None,0,0,ctypes.byref(pout)):
        raise OSError("DPAPI %d"%ctypes.windll.kernel32.GetLastError())
    try: return ctypes.string_at(pout.pbData,pout.cbData)
    finally: ctypes.windll.kernel32.LocalFree(pout.pbData)

def master_key(userdata: Path) -> bytes:
    d=json.loads((userdata/"Local State").read_text(encoding="utf-8",errors="ignore"))
    raw=base64.b64decode(d["os_crypt"]["encrypted_key"])
    return unprotect(raw[5:])

# ---------------- 搜狗 hash1024 ----------------
def hash1024(w, nr, esi16: bytes) -> bytes:
    """dt = E(esi16); 迭代 64 次互相加密，拼成 1024 字节。"""
    out = b""
    cur = esi16
    for _ in range(64):
        cur = enc_block(w, nr, cur)
        out += cur
    return out

def sogou_crypt(key: bytes, data: bytes, decrypt=True) -> bytes:
    """按 1024 字节分段做异或流。"""
    w, nr = expand256(key)
    buf = bytearray(data)
    total = len(buf)
    seg = 0
    for off in range(0, total, 1024):
        seg += 1
        chunk = buf[off:off+1024]
        # esi16 = 计数器(4B, LE) + 该段最后 12 字节
        tail12 = bytes(chunk[-12:]) if len(chunk) >= 12 else bytes(chunk).ljust(12, b"\0")
        esi16 = seg.to_bytes(4, "little") + tail12
        h = hash1024(w, nr, esi16)
        for i in range(len(chunk)):
            chunk[i] ^= h[i]
        # 原文：还要把 16..23 字节再异或回去（8 字节）
        for j in range(16, 24):
            if j < len(chunk):
                chunk[j] ^= h[j]
        buf[off:off+1024] = chunk
    return bytes(buf)

def try_key(label, key, ctxt):
    pt = sogou_crypt(key, ctxt)
    ok = pt.lstrip().startswith(b"{")
    print(f"  [{label:30s}] ok={ok}  {pt[:60]!r}")
    if ok:
        try:
            obj = json.loads(pt.decode("utf-8"))
            if "roots" in obj:
                print(f"      ★★★ 解出合法书签 JSON！")
                return pt
        except Exception as e:
            print(f"      (JSON 解析失败: {e})")
    return None

base = Path(r"C:/Users/Cedar/AppData/Local/Sogou/SogouExplorer/User Data")
mk = master_key(base)
print(f"DPAPI 主密钥({len(mk)}B): {mk.hex()}\n")

blob = (base/"Default"/"Bookmarks_01").read_bytes()
iv = blob[6:38]                      # 32 hex chars
ctxt = binascii.unhexlify(blob[38:-1])

print("=== 用不同密钥来源尝试（A: key=copy2(getlast16(orikey))）===")
# getlast16(orikey) 的几种理解：
#  a) 取主密钥后16字节再复制一份 -> 32B
try_key("last16*2", mk[-16:]*2, ctxt)
#  b) 取 iv(32 ascii) 的后16再复制
try_key("iv_ascii_last16*2", iv[-16:]*2, ctxt)
#  c) 主密钥原样 32B
try_key("master32", mk, ctxt)
#  d) 主密钥前16*2 / 后16+前16
try_key("first16*2", mk[:16]*2, ctxt)
try_key("last16+first16", mk[-16:]+mk[:16], ctxt)
try_key("first16+last16", mk[:16]+mk[-16:], ctxt)
