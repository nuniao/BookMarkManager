# -*- coding: utf-8 -*-
"""多连接 + 连接内并行读取的下载器（应对"每连接限速"的网络）。

用法: python -u _fastget.py <url> <目标文件> [连接数] [每连接并行读]
分块结果先写临时文件，全部完成后拼接，避免占用大量内存。
"""
from __future__ import annotations

import os
import shutil
import sys
import threading
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
CHUNK = 2 << 20      # 每个连接负责 2MB
SUB = 256 << 10      # 连接内每次并行读取 256KB
LOCK = threading.Lock()
PROGRESS = {"bytes": 0}


def head_size(url: str) -> int:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as resp:
        return int(resp.headers.get("Content-Length") or 0)


def read_span(url: str, start: int, end: int, out: bytearray, offset: int,
              tries: int = 25, subtries: int = 8) -> None:
    """读取 [start, end] 到 out[offset:offset+len]。"""
    need = end - start + 1
    got = 0
    while got < need:
        s = start + got
        e = min(s + SUB - 1, end)
        ok = False
        for attempt in range(subtries):
            try:
                req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={s}-{e}"})
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = resp.read()
                if len(data) != e - s + 1:
                    raise IOError(f"short {len(data)}/{e - s + 1}")
                out[offset + got:offset + got + len(data)] = data
                got += len(data)
                with LOCK:
                    PROGRESS["bytes"] += len(data)
                ok = True
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.8)
        if not ok:
            raise IOError(f"span {s}-{e} failed after {subtries} subtries")


def fetch_chunk(url: str, start: int, end: int, dst: str, threads: int) -> None:
    need = end - start + 1
    buf = bytearray(need)
    sub_size = max(SUB, -(-need // max(threads, 1)))
    spans = [(i, min(i + sub_size - 1, need - 1)) for i in range(0, need, sub_size)]
    errors: list[BaseException] = []

    def worker(rel_start: int, rel_end: int) -> None:
        try:
            read_span(url, start + rel_start, start + rel_end, buf, rel_start)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    ts = [threading.Thread(target=worker, args=(s, e), daemon=True) for s, e in spans]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    if errors:
        raise errors[0]
    with open(dst, "wb") as fh:
        fh.write(buf)


def main() -> int:
    url, dst = sys.argv[1], sys.argv[2]
    nconn = int(sys.argv[3]) if len(sys.argv) > 3 else 16
    nread = int(sys.argv[4]) if len(sys.argv) > 4 else 6
    size = head_size(url)
    parts = [(s, min(s + CHUNK - 1, size - 1)) for s in range(0, size, CHUNK)]
    tmp = dst + ".parts"
    os.makedirs(tmp, exist_ok=True)
    have = [os.path.exists(os.path.join(tmp, f"{i:05d}")) and
            os.path.getsize(os.path.join(tmp, f"{i:05d}")) == e - s + 1
            for i, (s, e) in enumerate(parts)]
    PROGRESS["bytes"] = sum(os.path.getsize(os.path.join(tmp, f"{i:05d}"))
                            for i in range(len(parts)) if have[i])
    todo = [i for i in range(len(parts)) if not have[i]]
    print(f"size={size/1048576:.2f} MB parts={len(parts)} todo={len(todo)} "
          f"conns={nconn} read/conn={nread}", flush=True)
    t0 = time.time()
    while todo:
        batch, todo = todo[:nconn], todo[nconn:]
        errs: list[BaseException] = []

        def run(i: int) -> None:
            s, e = parts[i]
            try:
                fetch_chunk(url, s, e, os.path.join(tmp, f"{i:05d}"), nread)
            except BaseException as exc:  # noqa: BLE001
                errs.append(exc)

        ts = [threading.Thread(target=run, args=(i,), daemon=True) for i in batch]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        for i in batch:
            if not os.path.exists(os.path.join(tmp, f"{i:05d}")):
                todo.append(i)
        el = max(time.time() - t0, 1e-6)
        print(f"  {PROGRESS['bytes']/1048576:.1f}/{size/1048576:.1f} MB  "
              f"{el:.0f}s  {PROGRESS['bytes']/1048576/el:.2f} MB/s  retry={len(todo)}", flush=True)
    with open(dst, "wb") as out:
        for i in range(len(parts)):
            with open(os.path.join(tmp, f"{i:05d}"), "rb") as fh:
                shutil.copyfileobj(fh, out, 1 << 20)
    print(f"DONE {dst} {os.path.getsize(dst)/1048576:.2f} MB in {time.time()-t0:.0f}s", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
