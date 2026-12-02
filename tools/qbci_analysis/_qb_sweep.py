# -*- coding: utf-8 -*-
"""QBCI01 全参数扫描：用 DPAPI 主密钥对所有可能的密钥派生/IV/模式组合做穷举。"""
import sys, base64, json, ctypes, hashlib, itertools
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from ctypes import wintypes
exec(open("_sg_probe.py", encoding="utf-8").read().split("# ---- 回环")[0])

class BLOB(ctypes.Structure):
    _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_char))]
def unp(bl):
    buf=ctypes.create_string_buffer(bl,len(bl))
    pi=BLOB(len(bl),ctypes.cast(buf,ctypes.POINTER(ctypes.c_char)));po=BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(pi),None,None,None,0,0,ctypes.byref(po)):
        raise OSError(ctypes.windll.kernel32.GetLastError())
    try: return ctypes.string_at(po.pbData,po.cbData)
    finally: ctypes.windll.kernel32.LocalFree(po.pbData)

base=Path(r"C:/Users/Cedar/AppData/Local/Sogou/SogouExplorer/User Data")
mk=unp(base64.b64decode(json.loads((base/"Local State").read_text(encoding="utf-8",errors="ignore"))["os_crypt"]["encrypted_key"])[5:])

def dec_ctr(key, iv, ct, base_ctr=0):
    W,NR=expand(key); out=bytearray()
    for i in range(0,len(ct),16):
        ks=enc(W,NR,iv+((base_ctr+i//16)%(1<<32)).to_bytes(4,'big'))
        out+=bytes(ct[i+j]^ks[j] for j in range(len(ct[i:i+16])))
    return bytes(out)

def dec_ecb(key, ct):
    W,NR=expand(key)
    return b"".join(enc(W,NR,ct[i:i+16]) for i in range(0,len(ct)//16*16,16))

def dec_cbc(key, iv, ct):
    W,NR=expand(key); prev=iv; out=bytearray()
    for i in range(0,len(ct)//16*16,16):
        blk=ct[i:i+16]
        d=bytes(a^b for a,b in zip(enc(W,NR,blk), prev))
        out+=d; prev=blk
    return bytes(out)

# 读 QBCI01（用小的那个 4223B，速度快）
f=base/"Default/Bookmarks_01"
raw=f.read_bytes()
print("文件:", f.name, len(raw), "字节")
print("头:", raw[:6], "第二段:", raw[6:38])
h1=raw[6:38].decode('ascii','ignore')
ct=bytes.fromhex(raw[38:-1].decode('ascii','ignore'))
print("第二段(16B hex):", h1, "->", bytes.fromhex(h1).hex())
print("密文长度:", len(ct), "前32B:", ct[:32].hex())
print()

iv_variants = {
    "h1(16B)": bytes.fromhex(h1),
    "全0": b"\0"*16,
}
key_variants = {
    "mk(32B直接)": mk,
    "md5(mk)": hashlib.md5(mk).digest(),
    "sha256(mk)": hashlib.sha256(mk).digest(),
    "md5(h1)": hashlib.md5(bytes.fromhex(h1)).digest(),
    "sha256(h1)": hashlib.sha256(bytes.fromhex(h1)).digest(),
    "mk[:16]": mk[:16],
}
ctr_bases=[0,1,2]

best=[]
for kn,kv in key_variants.items():
    for ivn,iv in iv_variants.items():
        for cb in ctr_bases:
            try: pt=dec_ctr(kv,iv,ct,cb)
            except: continue
            if b"http" in pt or b"<" in pt or b"{" in pt:
                best.append((kn,ivn,f"CTR base={cb}",pt[:60]))
    # ECB
    try:
        pt=dec_ecb(kv,ct)
        if b"http" in pt: best.append((kn,"-","ECB",pt[:60]))
    except: pass

print("命中组合:", len(best))
for b in best[:20]: print("  ", b)

# 输出一个 CTR(h1, base=0) 的样本看看熵
pt=dec_ctr(mk, bytes.fromhex(h1), ct, 0)
print("\n样本(mk, h1, base=0) 前32B:", pt[:32].hex())
print("可打印字节占比:", sum(32<=x<127 for x in pt[:256])/256)
