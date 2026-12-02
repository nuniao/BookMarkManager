# -*- coding: utf-8 -*-
"""favicon 抓取纯逻辑：不依赖任何 UI / PyQt。

职责边界：
  * 本模块只负责「从书签 URL 解析主机名 → 拼装 favicon 候选地址 → 按超时抓取并校验图片字节」。
  * 并发调度（批次 / 间隔 / 线程）由 ui 层的 FaviconLoader 负责，这里只暴露同步的抓取函数，
    便于在后台线程中调用、也便于离线单测。

图标来源（只访问书签站点自身，不向第三方泄露浏览记录）：
  1) <scheme>://<host>/favicon.ico                       （站点自带，沿用书签的 http/https）
  2) https://<host>/favicon.ico                          （书签是 http 时的兜底）
  3) 全部失败 → 返回 b''，由调用方回退到统一默认占位图标。

旧实现优先请求 ``www.google.com/s2/favicons``，等于把用户的每个书签域名都发给
第三方，与“本地优先、数据不上传”的产品承诺冲突，已移除。
"""
from __future__ import annotations

import threading
import urllib.request
from collections import OrderedDict
from urllib.parse import urlparse

# host -> 图标字节（b"" 表示已确认失败，避免反复重试同一站点）。
# 用 LRU 限定上限，避免长期使用后缓存无限增长。
MAX_FAVICON_CACHE = 2048
_FAVICON_CACHE: OrderedDict[str, bytes] = OrderedDict()
_CACHE_LOCK = threading.Lock()

# 单个 favicon 请求的最长等待时间（秒）
FAVICON_TIMEOUT = 5.0
# 单张 favicon 最大接受字节数（防异常大响应）：256 KiB
MAX_FAVICON_BYTES = 256 * 1024
# 部分站点对无 UA 的请求直接返回 403，带一个常规浏览器 UA
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# 常见图片文件头魔数（用于粗略校验下载到的字节真的是图片）
_IMAGE_MAGICS = (
    b"\x89PNG",            # PNG
    b"\xff\xd8\xff",       # JPEG
    b"GIF87a",             # GIF
    b"GIF89a",             # GIF
    b"\x00\x00\x01\x00",   # ICO（BITMAPINFOHEADER 前的保留字）
    b"BM",                 # BMP
    b"RIFF",               # WEBP（以 RIFF 容器开头）
)


def host_of(url: str) -> str:
    """从书签 URL 取出主机名（去掉前导 www.），失败返回空串。"""
    try:
        netloc = urlparse(url).netloc
        if not netloc:
            # 有些书签 URL 可能缺 scheme，urlparse 会把整串塞进 path
            netloc = urlparse(url).path
        host = netloc.split("@")[-1].split(":")[0]
    except (ValueError, AttributeError):
        host = ""
    if host.startswith("www."):
        host = host[4:]
    return host.lower().strip()


def favicon_candidates(url: str) -> list[str]:
    """按优先级拼装 favicon 候选地址（只使用站点自身的 favicon.ico）。"""
    host = host_of(url)
    if not host:
        return []
    parsed = urlparse(url if "://" in url else f"https://{url}")
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        scheme = "https"
    hosts = [host]
    if not host.startswith("www."):
        hosts.append("www." + host)          # 少数站点只在 www 主机上提供图标
    candidates: list[str] = []
    for candidate_scheme in (scheme, "https"):
        for name in hosts:
            item = f"{candidate_scheme}://{name}/favicon.ico"
            if item not in candidates:
                candidates.append(item)
    return candidates


def is_image_bytes(data: bytes) -> bool:
    """粗略判断字节是否为图片（看文件头魔数）。空字节直接判否。"""
    if not data:
        return False
    return any(data.startswith(magic) for magic in _IMAGE_MAGICS)


def fetch_favicon_bytes(url: str, timeout: float = FAVICON_TIMEOUT) -> bytes:
    """抓取某个书签 URL 的 favicon 字节（同步阻塞，调用方应在后台线程执行）。

    依次尝试候选地址，成功取到图片字节即返回；全部失败返回 b''（调用方回退默认占位）。
    任一来源的异常都被吞掉，不影响继续尝试下一个来源。

    结果按 host 缓存：切换主题 / 重绘书签树时会重复请求同一批 URL，
    直接命中缓存可避免无谓的网络往返；失败也会缓存 b'' 防止重试风暴。
    """
    host = host_of(url)
    if not host:
        return b""
    with _CACHE_LOCK:
        cached = _FAVICON_CACHE.get(host)
        if cached is not None:
            _FAVICON_CACHE.move_to_end(host)
            return cached

    candidates = favicon_candidates(url)
    result = b""
    for candidate in candidates:
        try:
            req = urllib.request.Request(
                candidate, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read(MAX_FAVICON_BYTES)
            if is_image_bytes(data):
                result = data
                break
        except Exception:  # noqa: BLE001 - 来源失败就换下一个，不应中断整体加载
            continue

    with _CACHE_LOCK:
        _FAVICON_CACHE[host] = result
        _FAVICON_CACHE.move_to_end(host)
        while len(_FAVICON_CACHE) > MAX_FAVICON_CACHE:
            _FAVICON_CACHE.popitem(last=False)
    return result
