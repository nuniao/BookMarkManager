# -*- coding: utf-8 -*-
"""分块、可断点续传的 wheel 下载器（打印进度，便于诊断网络卡顿）。"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

WS = r"E:\DSH\书签管理器"
CACHE = os.path.join(WS, "_dl")
os.makedirs(CACHE, exist_ok=True)


def fetch(url: str, dst: str, chunk: int = 1 << 20, tries: int = 60) -> None:
    for attempt in range(1, tries + 1):
        have = os.path.getsize(dst) if os.path.exists(dst) else 0
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        if have:
            headers["Range"] = f"bytes={have}-"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                length = resp.headers.get("Content-Length")
                partial = resp.status == 206 and have
                total = (have + int(length)) if (length and partial) else (int(length) if length else 0)
                base = have if partial else 0
                got = base
                last = time.time()
                with open(dst, "ab" if partial else "wb") as fh:
                    while True:
                        block = resp.read(chunk)
                        if not block:
                            break
                        fh.write(block)
                        got += len(block)
                        if time.time() - last > 3:
                            last = time.time()
                            pct = f" ({got * 100 // total}%)" if total else ""
                            print(f"  {os.path.basename(dst)}: {got/1048576:.1f}/"
                                  f"{total/1048576:.1f} MB{pct}", flush=True)
                if total and got >= total:
                    print(f"  done {os.path.basename(dst)} {got/1048576:.1f} MB", flush=True)
                    return
                print(f"  short read {got}/{total}, retry {attempt}", flush=True)
        except urllib.error.HTTPError as exc:
            if exc.code == 416:  # 本地文件已完整，重新整取
                print(f"  local file complete, re-download full ({attempt})", flush=True)
                try:
                    os.remove(dst)
                except OSError:
                    pass
            else:
                print(f"  http error({attempt}): {exc}", flush=True)
                time.sleep(2)
        except Exception as exc:  # noqa: BLE001
            print(f"  error({attempt}): {type(exc).__name__}: {exc}", flush=True)
            time.sleep(2)
    raise SystemExit(f"download failed: {url}")


def main() -> int:
    plan_path = os.path.join(CACHE, "plan.json")
    if os.path.exists(plan_path):
        with open(plan_path, encoding="utf-8") as fh:
            plan = json.load(fh)
    else:
        plan = []
        for name in ("PyQt6", "PyQt6-Qt6", "PyQt6-sip"):
            with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=60) as r:
                data = json.load(r)
            ver = data["info"]["version"]
            pick = None
            for f in data["urls"]:
                fn = f["filename"]
                if fn.endswith(".whl") and "win_amd64" in fn and (
                        "cp313" in fn or "abi3" in fn or "py3-none" in fn):
                    pick = f
                    break
            if pick is None:
                raise SystemExit(f"no matching wheel for {name}")
            plan.append([name, ver, pick["filename"], pick["url"], pick["digests"]["sha256"]])
            print(f"resolved {name}=={ver}", flush=True)
        with open(plan_path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False, indent=2)

    for name, ver, fn, url, _sha in plan:
        dst = os.path.join(CACHE, fn)
        if os.path.exists(dst) and os.path.getsize(dst) == 0:
            os.remove(dst)
        size = os.path.getsize(dst) if os.path.exists(dst) else 0
        print(f"{name}=={ver} -> {fn} (have {size} bytes)", flush=True)
        fetch(url, dst)
    print("ALL WHEELS READY", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
