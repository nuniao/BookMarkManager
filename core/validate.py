# -*- coding: utf-8 -*-
"""书签链接有效性校验：并发请求，尽量轻量（HEAD 优先，必要时退回 GET）。"""
from __future__ import annotations

import itertools
import ssl
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from urllib.parse import urlsplit

TIMEOUT = 8
DEFAULT_WORKERS = 8     # 默认并发数：够快，又不至于对目标站点/本机造成过大压力

# 书签录入使用的协议白名单。javascript:/data: 等可执行内容不在这里，
# 避免"编辑详情页拒绝、添加对话框却放行"的不一致。
SAFE_BOOKMARK_SCHEMES = frozenset({
    "http", "https", "ftp", "file", "chrome", "edge", "about", "mailto",
})
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")

STATUS_OK = "ok"            # 可访问
STATUS_BAD = "bad"          # 明确失效（4xx/5xx、域名不存在）
STATUS_WARN = "warn"        # 可疑（超时、被网站拒绝、需要登录）
STATUS_SKIP = "skip"        # 非 http(s)，如 javascript: / file:
STATUS_PENDING = "pending"


@dataclass
class CheckResult:
    url: str
    status: str
    detail: str = ""

    @property
    def label(self) -> str:
        return {"ok": "有效", "bad": "失效", "warn": "存疑",
                "skip": "已跳过", "pending": "未校验"}.get(self.status, self.status)


def valid_bookmark_url(url: str) -> bool:
    """校验书签网址：非空、协议在白名单内，http(s)/ftp 必须有主机名。"""
    if not isinstance(url, str):
        return False
    raw = url.strip()
    if not raw or raw.startswith("-"):
        return False
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return False
    scheme = parsed.scheme.lower()
    if scheme not in SAFE_BOOKMARK_SCHEMES:
        return False
    if scheme in ("http", "https", "ftp") and not parsed.netloc:
        return False
    return True


# 复用的 SSL 上下文：一次校验可能并发上千条链接，每次请求都新建上下文开销明显。
# 默认开启证书校验；个别站点证书链不完整时，降级重试并标为“存疑”，
# 而不是像旧实现那样全局关闭校验（那样中间人可伪造检测结果）。
_SSL_CTX = ssl.create_default_context()
_SSL_LAX_CTX = ssl.create_default_context()
_SSL_LAX_CTX.check_hostname = False
_SSL_LAX_CTX.verify_mode = ssl.CERT_NONE


def _request(url: str, method: str, verify: bool = True):
    req = urllib.request.Request(url, method=method, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    })
    ctx = _SSL_CTX if verify else _SSL_LAX_CTX
    return urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx)


def _is_cert_error(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, ssl.SSLError)


def _http_result(url: str, method: str, verify: bool = True) -> CheckResult:
    """发一次请求并归类结果；网络层错误原样抛出，由 check_url 统一处理。"""
    try:
        with _request(url, method, verify) as resp:
            code = getattr(resp, "status", 200)
            if code < 400:
                return CheckResult(url, STATUS_OK, f"HTTP {code}")
            return CheckResult(url, STATUS_BAD, f"HTTP {code}")
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 405, 429, 503):        # 站点拒绝 HEAD：用 GET 复核
            try:
                with _request(url, "GET", verify) as resp:
                    return CheckResult(url, STATUS_OK, f"HTTP {resp.status}")
            except urllib.error.HTTPError as exc2:
                if exc2.code in (403, 429):
                    return CheckResult(url, STATUS_WARN, f"HTTP {exc2.code}（可能拒绝自动检测）")
                return CheckResult(url, STATUS_BAD, f"HTTP {exc2.code}")
            except Exception as exc2:  # noqa: BLE001
                return CheckResult(url, STATUS_WARN, f"{type(exc2).__name__}")
        if exc.code == 404 or exc.code == 410:
            return CheckResult(url, STATUS_BAD, f"HTTP {exc.code}（页面不存在）")
        if exc.code >= 500:
            return CheckResult(url, STATUS_WARN, f"HTTP {exc.code}（服务器错误）")
        return CheckResult(url, STATUS_WARN, f"HTTP {exc.code}")


def _url_error_result(url: str, exc: urllib.error.URLError) -> CheckResult:
    reason = str(getattr(exc, "reason", exc))
    if "Name or service not known" in reason or "getaddrinfo" in reason or "11001" in reason:
        return CheckResult(url, STATUS_BAD, "域名无法解析")
    if "timed out" in reason.lower():
        return CheckResult(url, STATUS_WARN, "连接超时")
    return CheckResult(url, STATUS_WARN, reason[:60])


def check_url(url: str) -> CheckResult:
    """检测单个链接。"""
    if not url or not url.lower().startswith(("http://", "https://")):
        return CheckResult(url, STATUS_SKIP, "非 http/https 链接")
    try:
        return _http_result(url, "HEAD", verify=True)
    except urllib.error.URLError as exc:
        if not _is_cert_error(exc):
            return _url_error_result(url, exc)
        # 证书校验失败：降级重试一次，结果标记为“存疑”而不是直接判失效
        try:
            result = _http_result(url, "HEAD", verify=False)
        except urllib.error.URLError as exc2:
            return _url_error_result(url, exc2)
        except Exception as exc2:  # noqa: BLE001
            return CheckResult(url, STATUS_WARN, f"{type(exc2).__name__}")
        result.status = STATUS_WARN
        result.detail = f"证书校验失败，已忽略证书重试（{result.detail}）"
        return result
    except Exception as exc:  # noqa: BLE001
        return CheckResult(url, STATUS_WARN, f"{type(exc).__name__}: {exc}"[:60])


def check_many(urls: list[str], workers: int = DEFAULT_WORKERS, progress=None,
               should_stop=None) -> dict[str, CheckResult]:
    """并发检测一批链接；progress 回调 (已完成数, 总数)，should_stop 用于中途取消。

    不一次性把所有 URL 提交给线程池：先提交 workers 个，完成一个补一个。
    这样点击取消后，排队中的任务可以立即撤销；仅已发出的 HTTP 请求需要等超时。
    """
    results: dict[str, CheckResult] = {}
    urls = [u for u in dict.fromkeys(urls) if u]
    total = len(urls)
    done = 0
    if not total:
        return results
    limit = max(1, min(workers, 32))
    stop = should_stop if should_stop is not None else (lambda: False)

    with ThreadPoolExecutor(max_workers=limit) as pool:
        iterator = iter(urls)
        futures: dict[object, str] = {}
        for url in itertools.islice(iterator, limit):
            futures[pool.submit(check_url, url)] = url

        while futures:
            if stop():
                for future in futures:
                    future.cancel()
                break
            finished, _pending = wait(futures, timeout=0.25,
                                      return_when=FIRST_COMPLETED)
            for future in finished:
                url = futures.pop(future)
                try:
                    results[url] = future.result()
                except Exception as exc:  # noqa: BLE001
                    results[url] = CheckResult(url, STATUS_WARN, f"{type(exc).__name__}")
                done += 1
                if progress is not None:
                    progress(done, total)
            # 完成一个补一个，保持并发度但不提前占用全部任务
            for url in itertools.islice(iterator, limit - len(futures)):
                futures[pool.submit(check_url, url)] = url
    return results
