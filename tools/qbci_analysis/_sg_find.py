# -*- coding: utf-8 -*-
import sys, sqlite3, shutil, tempfile, os
sys.stdout.reconfigure(encoding="utf-8")
from pathlib import Path
base=Path(r"C:/Users/Cedar/AppData/Local/Sogou/SogouExplorer/User Data")
tmp=Path(tempfile.gettempdir())/"_sgfind"; tmp.mkdir(exist_ok=True)
found=[]
for f in base.rglob("*"):
    if not f.is_file(): continue
    if not any(k in f.name for k in ("Login Data","Cookies","Web Data")): continue
    try:
        if f.stat().st_size < 2048: continue
        dst=tmp/(str(abs(hash(str(f))))+".db")
        shutil.copy2(f,dst)
        c=sqlite3.connect(str(dst))
        tabs={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "logins" in tabs:
            n=c.execute("SELECT count(*) FROM logins").fetchone()[0]
            ne=c.execute("SELECT count(*) FROM logins WHERE length(password_value)>0").fetchone()[0]
            if n: found.append((f,n,ne))
        if "cookies" in tabs:
            n=c.execute("SELECT count(*) FROM cookies").fetchone()[0]
            ne=c.execute("SELECT count(*) FROM cookies WHERE length(encrypted_value)>0").fetchone()[0]
            if n: found.append((f,f"cookies={n}",f"enc={ne}"))
        c.close()
    except Exception as e:
        pass
    finally:
        try: os.remove(dst)
        except: pass
for f,a,b in found:
    print(f"{f.relative_to(base)}  ->  {a} / 非空 {b}")
