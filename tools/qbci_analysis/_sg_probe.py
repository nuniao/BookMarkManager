# -*- coding: utf-8 -*-
import sys, sqlite3, base64, json, ctypes, shutil, tempfile, os
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from ctypes import wintypes

SBOX = bytes.fromhex(
'637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
'09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16')
RC=(1,2,4,8,16,32,64,128,27,54)
def xt(a): return ((a<<1)^0x1b)&0xff if a&128 else a<<1
def expand(k):
    nk=8;nr=14;w=[list(k[4*i:4*i+4]) for i in range(nk)]
    for i in range(nk,4*(nr+1)):
        t=list(w[i-1])
        if i%nk==0: t=t[1:]+t[:1];t=[SBOX[b] for b in t];t[0]^=RC[i//nk-1]
        elif i%nk==4: t=[SBOX[b] for b in t]
        w.append([w[i-nk][j]^t[j] for j in range(4)])
    return w,nr
def enc(w,nr,b):
    s=[b[i]^w[i//4][i%4] for i in range(16)]
    for r in range(1,nr+1):
        s=[SBOX[x] for x in s];t=s[:]
        for c in range(4):
            for rr in range(4): s[4*c+rr]=t[4*((c+rr)%4)+rr]
        if r!=nr:
            for c in range(4):
                a=s[4*c:4*c+4]
                s[4*c]=xt(a[0])^xt(a[1])^a[1]^a[2]^a[3]
                s[4*c+1]=a[0]^xt(a[1])^xt(a[2])^a[2]^a[3]
                s[4*c+2]=a[0]^a[1]^xt(a[2])^xt(a[3])^a[3]
                s[4*c+3]=xt(a[0])^a[0]^a[1]^a[2]^xt(a[3])
        s=[s[i]^w[4*r+i//4][i%4] for i in range(16)]
    return bytes(s)

# ---- 回环：用已知 FIPS-197 测试向量校验 AES-256 ----
K = bytes.fromhex("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
P = bytes.fromhex("00112233445566778899aabbccddeeff")
C = enc(*(expand(K)), P)
print("AES-256 回环:", C.hex(), "期望 8ea2b7ca516745bfeafc49904b496089",
      "=>", "✅正确" if C.hex()=="8ea2b7ca516745bfeafc49904b496089" else "❌错误")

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
d=json.loads((base/"Local State").read_text(encoding="utf-8",errors="ignore"))
print("os_crypt keys:", list(d["os_crypt"].keys()))
mk=unp(base64.b64decode(d["os_crypt"]["encrypted_key"])[5:])
print("主密钥:", mk.hex(), "长度", len(mk))
print()

# 探测各库里的加密列
targets = [
    ("Default/Login Data", "logins", ["origin_url","username_value","password_value"]),
    ("Default/8b3bc60c69051962/Login Data For Account", "logins", ["origin_url","username_value","password_value"]),
    ("Default/Web Data", "autofill", ["name","value"]),
    ("Default/Web Data", "credit_cards", ["name_on_card","card_number_encrypted"]),
]
tmp=Path(tempfile.gettempdir())/"_sgprobe"
tmp.mkdir(exist_ok=True)
for rel, tbl, cols in targets:
    src=base/rel
    if not src.exists():
        print(f"[跳过] {rel} 不存在"); continue
    dst=tmp/(src.name.replace(" ","_")+f"_{tbl}.db")
    try:
        shutil.copy2(src,dst)
    except Exception as e:
        print(f"[锁定] {rel}: {e}"); continue
    try:
        c=sqlite3.connect(str(dst))
        n=c.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
        print(f"[{rel} :: {tbl}] 行数={n}")
        if n:
            row=c.execute(f"SELECT {','.join(cols)} FROM {tbl} LIMIT 1").fetchone()
            for cn,cv in zip(cols,row):
                if isinstance(cv,bytes):
                    print(f"    {cn}: bytes[{len(cv)}] 头={cv[:16].hex()}")
                else:
                    print(f"    {cn}: {cv!r}")
        c.close()
    except Exception as e:
        print(f"[{rel} :: {tbl}] 读取失败: {e}")
    finally:
        try: os.remove(dst)
        except: pass
