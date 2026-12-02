# -*- coding: utf-8 -*-
"""QBCI01 破译：用 DPAPI 取出的密钥尝试 AES-CTR 各种计数器构造。"""
import sys, base64, json, binascii, ctypes, struct
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from ctypes import wintypes

# ---------- AES 纯 Python ----------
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
def expand(key):
    nk=len(key)//4; nr=nk+6
    w=[list(key[4*i:4*i+4]) for i in range(nk)]
    for i in range(nk,4*(nr+1)):
        t=list(w[i-1])
        if i%nk==0:
            t=t[1:]+t[:1]; t=[SBOX[b] for b in t]; t[0]^=RC[i//nk-1]
        elif nk>6 and i%nk==4: t=[SBOX[b] for b in t]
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

# ---------- DPAPI ----------
class BLOB(ctypes.Structure):
    _fields_=[("cbData",wintypes.DWORD),("pbData",ctypes.POINTER(ctypes.c_char))]
def unprotect(blob):
    buf=ctypes.create_string_buffer(blob,len(blob))
    pin=BLOB(len(blob),ctypes.cast(buf,ctypes.POINTER(ctypes.c_char))); pout=BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(pin),None,None,None,None,0,ctypes.byref(pout)):
        raise OSError("DPAPI fail %d"%ctypes.windll.kernel32.GetLastError())
    try: return ctypes.string_at(pout.pbData,pout.cbData)
    finally: ctypes.windll.kernel32.LocalFree(pout.pbData)

def get_key(userdata: Path) -> bytes:
    d=json.loads((userdata/"Local State").read_text(encoding="utf-8",errors="ignore"))
    raw=base64.b64decode(d["os_crypt"]["encrypted_key"])
    assert raw[:5]==b"DPAPI", raw[:5]
    return unprotect(raw[5:])

# ---------- CTR 变体 ----------
def ctr(key, iv, data, ctr_mode, start=0):
    w,nr=expand(key); out=bytearray(); blk=0
    for off in range(0,len(data),16):
        if ctr_mode=="be_iv_plus":      c=iv[:12]+struct.pack(">I",(start+blk)&0xffffffff)
        elif ctr_mode=="le_iv_plus":    c=iv[:12]+struct.pack("<I",(start+blk)&0xffffffff)
        elif ctr_mode=="be_full_plus":  c=(int.from_bytes(iv,"big")+start+blk).to_bytes(16,"big")
        elif ctr_mode=="le_full_plus":  c=(int.from_bytes(iv,"little")+start+blk).to_bytes(16,"little")
        elif ctr_mode=="be_iv_prepend": c=struct.pack(">I",(start+blk)&0xffffffff)+iv[:12]
        elif ctr_mode=="iv_nonce_prefix": c=iv+struct.pack(">I",(start+blk)&0xffffffff)
        elif ctr_mode=="be_iv_plus_1":  c=iv[:12]+struct.pack(">I",(start+blk+1)&0xffffffff)
        ks=enc_block(w,nr,c)
        chunk=data[off:off+16]
        out+=bytes(chunk[i]^ks[i] for i in range(len(chunk)))
        blk+=1
    return bytes(out)

KNOWN=[b'{"checksum":"","roots"', b'{"checksum": "", "roots": ']
def score(pt):
    for k in KNOWN:
        if pt.startswith(k): return "★★★ 命中!"
        n=0
        for i in range(min(len(k),len(pt))):
            if pt[i]==k[i]: n+=1
            else: break
        if n>=4: return f"前缀匹配{n}字节"
    return ""

base=Path(r"C:/Users/Cedar/AppData/Local/Sogou/SogouExplorer/User Data")
key=get_key(base)
print(f"密钥({len(key)}B): {key.hex()}")
blob=Path(base/"Default"/"Bookmarks_01").read_bytes()
magic=blob[:6]; iv=binascii.unhexlify(blob[6:38]); ctxt=binascii.unhexlify(blob[38:-1])
print(f"魔数={magic} IV={iv.hex()} 密文={len(ctxt)}B\n")

hit=False
for mode in ("be_iv_plus","le_iv_plus","be_full_plus","le_full_plus",
             "be_iv_prepend","iv_nonce_prefix","be_iv_plus_1"):
    for start in (0,1):
        pt=ctr(key,iv,ctxt,mode,start)
        s=score(pt)
        if s:
            print(f"  [{mode:16s} start={start}] {pt[:40]!r} {s}")
            if "命中" in s: hit=True
if not hit:
    print("  以上 CTR 变体均未命中，打印几个看是否接近：")
    for mode in ("be_iv_plus","le_iv_plus","be_full_plus"):
        pt=ctr(key,iv,ctxt,mode,0)
        print(f"    {mode:14s}: {pt[:32].hex(' ')}")
        print(f"                    {pt[:32]!r}")
print("\n命中结果:", hit)

# ================= 追加：更多假设 =================
print("\n" + "="*70)
print("追加假设测试")

# 假设 A: AES-GCM (v10 风格)，密钥32B，nonce=12B，tag=16B
# 结构可能是 QBCI01 + hex(iv16) + hex(ciphertext+tag)
# 先试：nonce 取 iv 前12B，密文去掉末16B tag
def gcm_like(key, nonce, ct):
    """AES-CTR with GHASH-derived counter start = 2 (GCM standard)."""
    w,nr=expand(key)
    out=bytearray()
    for blk in range(0, len(ct), 16):
        c = nonce + struct.pack(">I", 2 + blk//16)
        ks = enc_block(w,nr,c)
        chunk = ct[blk:blk+16]
        out += bytes(chunk[i]^ks[i] for i in range(len(chunk)))
    return bytes(out)

print("\n[假设A] GCM 风格: nonce=iv[:12], counter 从 2 开始")
pt = gcm_like(key, iv[:12], ctxt)
print("   ", pt[:40])
print("   ", score(pt))
# 也试 counter 从 1 开始
def gcm_like2(key, nonce, ct, base_ctr):
    w,nr=expand(key); out=bytearray()
    for blk in range(0, len(ct), 16):
        c = nonce + struct.pack(">I", base_ctr + blk//16)
        ks = enc_block(w,nr,c)
        chunk=ct[blk:blk+16]
        out += bytes(chunk[i]^ks[i] for i in range(len(chunk)))
    return bytes(out)
for bc in (0,1,2):
    pt=gcm_like2(key,iv[:12],ctxt,bc)
    print(f"   counter base={bc}: {pt[:36]!r} {score(pt)}")

# 假设 B: 密钥不是 32B 原样，而是前16B 或后16B
print("\n[假设B] 只用密钥的一部分")
for label, k2 in (("前16B", key[:16]), ("后16B", key[16:]), ("全32B", key)):
    for mode in ("be_iv_plus","le_iv_plus"):
        pt = ctr(k2, iv, ctxt, mode, 0)
        s = score(pt)
        if s: print(f"   {label} {mode}: {pt[:36]!r} {s}")

# 假设 C: iv 是前16字节的 hex 字符串的 ascii 表示
print("\n[假设C] iv 用 ascii 十六进制字符串当 nonce")
iv_ascii = blob[6:22]  # 前16个hex字符的ascii
for k2 in (key, key[:16]):
    pt = ctr(k2, iv_ascii.ljust(16,b'\0')[:16], ctxt, "be_iv_plus", 0)
    print(f"   key{len(k2)}B: {pt[:36]!r} {score(pt)}")

# 假设 D: 明文中不含 checksum，直接是 roots JSON（服务端格式）
print("\n[假设D] 明文不以 { 开头（可能先有长度头）")
ALT = [b'{"roots":', b'{"version":', b'{"checksum"', b'{']
for mode in ("be_iv_plus","le_iv_plus","be_full_plus"):
    pt=ctr(key,iv,ctxt,mode,0)
    printable = sum(1 for b in pt[:64] if 32<=b<127)
    print(f"   {mode:14s} 可打印率={printable}/64  首8B={pt[:8].hex()}")

# 假设 E: 也许根本是 zlib/gzip 压缩后加密，或密文前有额外长度字段
print("\n[假设E] 去密文尾部1字节后不同偏移")
for off in (0,1,16):
    pt=ctr(key,iv,ctxt[off:],"be_iv_plus",0)
    print(f"   偏移{off}: {pt[:32]!r}")
