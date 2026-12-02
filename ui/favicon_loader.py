# -*- coding: utf-8 -*-
"""异步 favicon 加载器：分批次、限并发、带间隔，绝不阻塞 UI。

设计要点：
  * 抓取在后台守护线程执行，结果以**原始字节**经 pyqtSignal 回主线程，
    由主线程转成 QIcon（QPixmap / QIcon 只能在 GUI 线程安全使用）。
  * 每批最多 batch_size 个并发，批与批之间间隔 interval_ms，
    避免一次性向网络发起大量请求。
  * 键使用调用方分配的**自增序号**（而非 id(QTreeWidgetItem)），
    重建书签树后旧结果不会误套到新节点上。
  * reset() 用独立的 stop_event 取消旧任务：切源 / 重绘树时旧线程立即失效。
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import QObject, pyqtSignal

from core.favicon import fetch_favicon_bytes


class FaviconLoader(QObject):
    """后台分批抓取 favicon；icon_ready 携带 (key, bytes | None)。"""

    icon_ready = pyqtSignal(int, object)      # (key, 图片字节或 None)
    progress = pyqtSignal(int, int)           # (已完成, 总数)

    def __init__(self, parent=None, batch_size: int = 6,
                 interval_ms: int = 250, timeout: float = 4.0) -> None:
        super().__init__(parent)
        self.batch_size = max(1, int(batch_size))
        self.interval_ms = max(0, int(interval_ms))
        self.timeout = float(timeout)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._queue: list[tuple[int, str]] = []
        self._queue_lock = threading.Lock()
        self._thread_lock = threading.Lock()
        self._total = 0
        self._done = 0

    # ------------------------------------------------------------------
    def reset(self, jobs: list[tuple[int, str]]) -> None:
        """用新任务列表替换当前任务（切源 / 重绘树时调用）。"""
        self.stop()
        self._stop = threading.Event()
        with self._queue_lock:
            self._queue = list(jobs)
            self._total = len(jobs)
            self._done = 0
        self._thread = None              # 旧线程用旧 stop 事件自行退出
        if self._queue:
            self._ensure_thread()

    def enqueue(self, jobs: list[tuple[int, str]]) -> None:
        """追加任务（懒加载：滚动到可见区域时再补抓）。"""
        if not jobs:
            return
        with self._queue_lock:
            self._queue.extend(jobs)
            self._total += len(jobs)
        self._ensure_thread()

    def stop(self) -> None:
        """请求停止当前加载（不等待线程退出，daemon 线程会自行结束）。"""
        self._stop.set()
        with self._queue_lock:
            self._queue.clear()

    # ------------------------------------------------------------------
    def _ensure_thread(self) -> None:
        with self._thread_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._run,
                args=(self._stop, self.batch_size, self.interval_ms, self.timeout),
                name="favicon-loader", daemon=True)
            self._thread.start()

    def _run(self, stop: threading.Event, batch_size: int,
             interval_ms: int, timeout: float) -> None:
        while not stop.is_set():
            with self._queue_lock:
                batch = self._queue[:batch_size]
                del self._queue[:batch_size]
            if not batch:
                return

            # 一批内用守护线程并发抓取（守护线程不会在退出时拖住进程）
            results: dict[int, bytes] = {}

            def worker(key: int, url: str, _out: dict[int, bytes] = results) -> None:
                try:
                    _out[key] = fetch_favicon_bytes(url, timeout)
                except Exception:  # noqa: BLE001
                    _out[key] = b""

            threads = [threading.Thread(target=worker, args=(key, url), daemon=True)
                       for key, url in batch]
            for thread in threads:
                thread.start()
            # join 上限略大于单条超时，防止个别卡死拖住整批
            for thread in threads:
                thread.join(timeout + 1.0)

            for key, _url in batch:
                if stop.is_set():
                    return
                self._done += 1
                self.icon_ready.emit(key, results.get(key, b"") or None)
            self.progress.emit(self._done, max(self._total, self._done))
            # 批间间隔，避免连续轰炸网络
            if stop.wait(interval_ms / 1000.0):
                return
