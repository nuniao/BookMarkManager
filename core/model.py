# -*- coding: utf-8 -*-
"""书签数据模型：所有浏览器适配器统一转换成本结构，便于跨浏览器合并/导入导出。"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field


def _new_id() -> str:
    return uuid.uuid4().hex


def chrome_time(value: str | None) -> int:
    """Chromium 书签时间（1601-01-01 起的微秒数）-> Unix 时间戳（秒）。"""
    if not value:
        return int(time.time())
    try:
        return int(int(value) / 1_000_000 - 11644473600)
    except (TypeError, ValueError):
        return int(time.time())


def to_chrome_time(ts: int) -> str:
    """Unix 时间戳（秒）-> Chromium 书签时间字符串。"""
    return str(int((ts + 11644473600) * 1_000_000))


def fmt_time(ts: int) -> str:
    """Unix 时间戳 -> 'YYYY-MM-DD HH:MM'，无效时间显示为空。"""
    if not ts or ts <= 0:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (OSError, ValueError):
        return ""


@dataclass
class Bookmark:
    """一个书签或文件夹节点。"""

    name: str
    url: str = ""                       # 文件夹为空
    children: list["Bookmark"] = field(default_factory=list)
    date_added: int = field(default_factory=lambda: int(time.time()))
    date_modified: int = 0
    guid: str = field(default_factory=_new_id)
    source: str = ""                    # 来源浏览器 key / html 文件
    id: str = field(default_factory=_new_id)
    partition: str = ""                 # 所属分区（如 firefox 的 menu/toolbar/unfiled/mobile）

    # ---------------- 基本属性 ----------------
    @property
    def is_folder(self) -> bool:
        return not self.url

    def clone(self, deep: bool = True) -> "Bookmark":
        node = Bookmark(
            name=self.name, url=self.url,
            date_added=self.date_added, date_modified=self.date_modified,
            guid=self.guid, source=self.source, id=self.id,
            partition=self.partition,
        )
        if deep:
            node.children = [c.clone(True) for c in self.children]
        return node

    # ---------------- 统计 / 遍历 ----------------
    def count_sites(self) -> int:
        """书签（非文件夹）数量。

        显式栈迭代：导入的 HTML 可以任意深层嵌套 <DL>，递归实现在超深
        结构上会触发 RecursionError。
        """
        total = 0
        stack = [self]
        while stack:
            node = stack.pop()
            if node.is_folder:
                stack.extend(node.children)
            else:
                total += 1
        return total

    def count_folders(self) -> int:
        """文件夹数量（含自身，若自身是文件夹）。"""
        total = 0
        stack = [self]
        while stack:
            node = stack.pop()
            if node.is_folder:
                total += 1
                stack.extend(node.children)
        return total

    def iter_sites(self):
        """深度优先遍历所有书签节点（不含文件夹，迭代实现，避免深树递归溢出）。"""
        stack = [self]
        while stack:
            node = stack.pop()
            if node.is_folder:
                stack.extend(reversed(node.children))
            else:
                yield node

    def find_folder(self, name: str) -> "Bookmark | None":
        if self.is_folder and self.name == name:
            return self
        for child in self.children:
            hit = child.find_folder(name)
            if hit is not None:
                return hit
        return None

    # ---------------- 结构操作 ----------------
    def add_child(self, node: "Bookmark") -> "Bookmark":
        self.children.append(node)
        return node

    def merge(self, other: "Bookmark", dedup: bool = False) -> None:
        """把 other 合并进本节点（同名文件夹递归合并）。"""
        existing_urls = {s.url for s in self.iter_sites()} if dedup else None
        for child in other.children:
            if child.is_folder:
                target = next(
                    (c for c in self.children if c.is_folder and c.name == child.name), None)
                if target is None:
                    target = Bookmark(name=child.name, source=child.source,
                                      date_added=child.date_added,
                                      partition=child.partition)
                    self.children.append(target)
                target.merge(child, dedup)
            else:
                if existing_urls is not None:
                    if child.url in existing_urls:
                        continue
                    existing_urls.add(child.url)
                self.children.append(child.clone(False))

    def sort_recursive(self, folders_first: bool = True) -> None:
        """递归排序：每一层先按“文件夹优先”，再对子文件夹继续排序。

        旧实现只排顶层，名字里的 "recursive" 名不副实；现在真正下探到所有层级。
        """
        key = (lambda c: 0 if c.is_folder else 1) if folders_first else (lambda c: c.name)
        self.children.sort(key=key)
        for child in self.children:
            if child.is_folder:
                child.sort_recursive(folders_first)

    def to_lines(self, depth: int = 0):
        """展开为 (层级, 是否文件夹, 名称, 网址) 便于打印/预览（迭代实现）。"""
        stack = [(node, depth) for node in reversed(self.children)]
        while stack:
            node, level = stack.pop()
            yield (level, node.is_folder, node.name, node.url)
            if node.is_folder:
                stack.extend((child, level + 1) for child in reversed(node.children))

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        kind = "目录" if self.is_folder else "书签"
        return f"<{kind} {self.name!r} 子项={len(self.children)}>"


def make_root(name: str = "书签栏", source: str = "") -> Bookmark:
    """建一个根节点（对应各浏览器的书签栏）。"""
    return Bookmark(name=name, source=source)


def build_from_lines(lines, source: str = "") -> Bookmark:
    """从 (层级, 是否文件夹, 名称, 网址) 序列构建树，主要用于测试。"""
    root = make_root(source=source)
    stack = [root]
    for depth, is_folder, name, url in lines:
        while len(stack) > depth + 1:
            stack.pop()
        parent = stack[-1]
        if is_folder:
            node = Bookmark(name=name, source=source)
            parent.children.append(node)
            stack.append(node)
        else:
            parent.children.append(Bookmark(name=name, url=url, source=source))
    return root
