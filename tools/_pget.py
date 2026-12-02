# -*- coding: utf-8 -*-
"""多连接并行分块下载器：绕过单连接限速（每连接仅约 0.05MB/s 时很有用）。

用法: python -u _pget.py <url> <目标文件> [线程数]
"""
from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
CHUNK = 4 << 20  # 每块 4MB


def head_size(url: str) -> tuple[int, bool]:
    req = urllib.request.Request(url, headers=UA, method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        size = int(resp.headers.get("Content-Length") or 0)
        ranges = resp.headers.get("Accept-Ranges", "").lower() == "bytes"
    return size, ranges


def get_range(url: str, start: int, end: int, buf: dict, idx: int, tries: int = 30) -> None:
    for attempt in range(1, tries + 1):
        try:
            req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={start}-{end}"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = bytearray()
                while True:
                    block = resp.read(1 << 18)
                    if not block:
                        break
                    data.extend(block)
            if len(data) != end - start + 1:
                raise IOError(f"short {len(data)}/{end - start + 1}")
            buf[idx] = bytes(data)
            return
        except Exception as exc:  # noqa: BLE001
            if attempt % 5 == 0:
                print(f"  part{idx} retry {attempt}: {type(exc).__name__}: {exc}", flush=True)
            time.sleep(1.5)
    raise SystemExit(f"part{idx} failed")


def main() -> int:
    url, dst = sys.argv[1], sys.argv[2]
    nthreads = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    size, ranges = head_size(url)
    print(f"size={size/1048576:.2f} MB accept-ranges={ranges} threads={nthreads}", flush=True)
    if not size:
        raise SystemExit("no content-length")
    parts = [(s, min(s + CHUNK - 1, size - 1)) for s in range(0, size, CHUNK)]
    buf: dict[int, bytes] = {}
    t0 = time.time()
    pending = list(range(len(parts)))
    while pending:
        batch, pending = pending[:nthreads], pending[nthreads:]
        threads = []
        for idx in batch:
            s, e = parts[idx]
            t = threading.Thread(target=get_range, args=(url, s, e, buf, idx), daemon=True)
            t.start()
            threads.append(t)
        for t in threads:
            t.join()
        done = len(buf)
        got = sum(len(v) for v in buf.values())
        el = time.time() - t0
        print(f"  {done}/{len(parts)} 块  {got/1048576:.1f}/{size/1048576:.1f} MB  "
              f"{el:.0f}s  {got/1048576/max(el,1e-6):.2f} MB/s", flush=True)
    with open(dst, "wb") as fh:
        for idx in range(len(parts)):
            fh.write(buf[idx])
    print(f"DONE {dst} {os.path.getsize(dst)/1048576:.2f} MB in {time.time()-t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
