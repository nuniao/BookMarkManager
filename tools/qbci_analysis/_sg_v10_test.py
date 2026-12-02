# -*- coding: utf-8 -*-
"""决定性验证：DPAPI 主密钥能否解开搜狗自己的 v10 (AES-256-GCM) 串。
若成功 -> 证明密钥链正确，QBCI01 也可用同一密钥；失败 -> 说明搜狗用了独立密钥体系。
"""
import sys, sqlite3, base64, json, ctypes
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

# ---- GHASH for GCM tag verify ----
def gmul(x, y):
    r = 0
    for i in range(128):
        if y >> (127 - i) & 1:
            r ^= x
        if x & 1:
            x = (x >> 1) ^ 0xE1000000000000000000000000000000
        else:
            x >>= 1
    return r
def ghash(h, aad, ct):
    def blk(b):
        return int.from_bytes(b.ljust(16, b'\0'), 'big')
    y = 0
    for i in range(0, len(aad), 16):
        y = gmul(y ^ blk(aad[i:i+16]), h)
    for i in range(0, len(ct), 16):
        y = gmul(y ^ blk(ct[i:i+16]), h)
    la = (len(aad) * 8).to_bytes(8, 'big')
    lc = (len(ct) * 8).to_bytes(8, 'big')
    y = gmul(y ^ blk(la + lc), h)
    return y.to_bytes(16, 'big')

def gcm_decrypt(w, nr, blob, aad=b''):
    assert blob[:3] == b"v10"
    nonce = blob[3:15]
    ct = blob[15:-16]
    tag = blob[-16:]
    ks0 = enc(w, nr, nonce + (0).to_bytes(4, 'big'))          # J0 for 12-byte nonce = IV||0x00000001
    h = int.from_bytes(enc(w, nr, b'\0'*16), 'big')
    out = bytearray()
    for i in range(0, len(ct), 16):
        ctr = nonce + (2 + i // 16).to_bytes(4, 'big')
        ks = enc(w, nr, ctr)
        ch = ct[i:i+16]
        out += bytes(ch[j] ^ ks[j] for j in range(len(ch)))
    calc = ghash(h, aad, bytes(ct))
    want = bytes(a ^ b for a, b in zip(calc, enc(w, nr, ks0)))
    return bytes(out), (want == tag), want, tag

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
mk=unp(base64.b64decode(d["os_crypt"]["encrypted_key"])[5:])
w,nr=expand(mk)
print("主密钥:", mk.hex())
print()

D=base/"Default"
c=sqlite3.connect(f'file:{(D/"Web Data").as_posix()}?mode=ro&immutable=1',uri=True)
rows=[r[0] for r in c.execute("SELECT url_hash FROM keywords WHERE hex(substr(url_hash,1,3))='763130' LIMIT 5")]
c.close()
print(f"取到 {len(rows)} 个真实 v10 串，逐个用主密钥解 GCM：")
for v in rows:
    pt, ok, want, tag = gcm_decrypt(w, nr, v)
    print(f"  ct={len(v)}B  TAG校验={'✅通过' if ok else '❌失败'}")
    print(f"    明文={pt[:44]!r}")
print()
print("结论：TAG 校验通过 => 密钥链正确（DPAPI->AES-256-GCM），QBCI01 应用同一密钥。")
