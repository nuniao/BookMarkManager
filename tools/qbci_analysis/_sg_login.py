# -*- coding: utf-8 -*-
import sys, sqlite3, base64, json, ctypes, shutil, tempfile, os
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
from ctypes import wintypes
sys.path.insert(0, "_core_test")
exec(open("_sg_probe.py", encoding="utf-8").read().split("# ---- 回环")[0])  # 复用 AES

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
W,NR=expand(mk)

src=base/"Default/8b3bc60c69051962/Login Data For Account"
tmp=Path(tempfile.gettempdir())/"_sgl.db"
shutil.copy2(src,tmp)
c=sqlite3.connect(str(tmp))
rows=c.execute("SELECT origin_url,username_value,password_value FROM logins").fetchall()
c.close(); os.remove(tmp)

def dec(blob):
    if not blob: return b"", "空"
    if blob[:3]!=b"v10": return b"", f"非v10({blob[:4]!r})"
    nonce=blob[3:15]; ct=blob[15:-16]; tag=blob[-16:]
    out=bytearray()
    for i in range(0,len(ct),16):
        ks=enc(W,NR,nonce+(2+i//16).to_bytes(4,'big'))
        out+=bytes(ct[i+j]^ks[j] for j in range(len(ct[i:i+16])))
    return bytes(out), ("v10,%dB"%len(blob))

for u,n,p in rows:
    pt,info=dec(p)
    print(f"URL={u!r}\n  用户={n!r}\n  密文={info}\n  解出={pt[:80]!r}\n")
