# -*- coding: utf-8 -*-
"""HTML 书签（Netscape Bookmark File Format）导入 / 导出。

导出格式兼容 Chrome / Edge / Firefox 的"导入书签"；
导入解析对不规范的文件尽量容错（缺 </DT>、属性缺失、大小写混乱等）。
"""
from __future__ import annotations

import html
import os
import re
import tempfile
import time
import uuid
from html.parser import HTMLParser
from pathlib import Path

from .model import Bookmark, chrome_time, to_chrome_time

EXPORT_HEADER = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<!-- This is an automatically generated file.
     It will be read and overwritten.
     DO NOT EDIT! -->
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
"""

EXPORT_FOOTER = """</DL><p>
"""


# --------------------------------------------------------------------------
# 导出
# --------------------------------------------------------------------------
def _attr(name: str, value: str) -> str:
    return f' {name}="{html.escape(value, quote=True)}"'


def _render_folder(node: Bookmark, indent: int) -> list[str]:
    pad = "    " * indent
    lines = [
        f"{pad}<DT><H3{_attr('ADD_DATE', str(node.date_added))}"
        f"{_attr('LAST_MODIFIED', str(node.date_modified or node.date_added))}>"
        f"{html.escape(node.name)}</H3>",
        f"{pad}<DL><p>",
    ]
    lines.extend(_render_children(node, indent + 1))
    lines.append(f"{pad}</DL><p>")
    return lines


def _render_site(node: Bookmark, indent: int) -> list[str]:
    pad = "    " * indent
    return [
        f'{pad}<DT><A HREF="{html.escape(node.url, quote=True)}"'
        f'{_attr("ADD_DATE", str(node.date_added))}'
        f'{_attr("LAST_MODIFIED", str(node.date_modified or node.date_added))}>'
        f"{html.escape(node.name)}</A>"
    ]


def _render_children(node: Bookmark, indent: int) -> list[str]:
    lines: list[str] = []
    for child in node.children:
        lines.extend(_render_folder(child, indent) if child.is_folder
                     else _render_site(child, indent))
    return lines


def export_html(root: Bookmark, path: str | Path, title: str = "Bookmarks") -> int:
    """把书签树写成 HTML 文件，返回导出的书签条数。"""
    body = _render_children(root, 1)
    text = EXPORT_HEADER + "\n".join(body) + ("\n" if body else "") + EXPORT_FOOTER
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # 先写同目录临时文件再原子替换：写入中途失败时不会截断用户已有文件。
    fd, tmp_name = tempfile.mkstemp(
        prefix=target.name + ".", suffix=".tmp", dir=target.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()
    return root.count_sites()


# --------------------------------------------------------------------------
# 导入
# --------------------------------------------------------------------------
class _BookmarkHTMLParser(HTMLParser):
    """解析 Netscape 书签 HTML。

    结构识别：
      <H3>名称</H3> -> 待定文件夹，紧随其后的 <DL> 开启它的子列表；
      <A HREF="…">名称</A> -> 书签，挂到当前文件夹；
      </DL> -> 结束当前文件夹；
      没有 <DL> 的 <H3>（空文件夹）在遇到下一个 DT/</DL> 时作为叶子挂上。
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Bookmark(name="导入的书签", source="html")
        self.stack: list[Bookmark] = [self.root]
        self.pending: Bookmark | None = None     # 已读到 <H3> 但还没等到 <DL>
        self.collecting: str | None = None       # "folder" / "site"
        self.buffer: list[str] = []
        self.attrs: dict[str, str] = {}
        self.count = 0

    # ---------------- 工具 ----------------
    @property
    def current(self) -> Bookmark:
        return self.stack[-1]

    @staticmethod
    def _ts(attrs: dict[str, str]) -> int:
        for key in ("add_date", "last_modified"):
            raw = attrs.get(key, "")
            if raw.isdigit():
                return int(raw)
        return 0

    def _flush_pending(self) -> None:
        """无处安放的待定文件夹：作为当前节点下的空文件夹。"""
        if self.pending is not None:
            self.current.children.append(self.pending)
            self.pending = None

    def _text(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.buffer)).strip()

    # ---------------- 回调 ----------------
    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        tag = tag.lower()
        if tag in ("dt", "dd"):
            self._flush_pending()
        elif tag == "h3":
            self._flush_pending()
            self.collecting, self.buffer = "folder", []
            self.attrs = {k.lower(): (v or "") for k, v in attrs}
        elif tag == "a":
            self._flush_pending()
            self.collecting, self.buffer = "site", []
            self.attrs = {k.lower(): (v or "") for k, v in attrs}
        elif tag == "dl":
            if self.pending is not None:
                self.current.children.append(self.pending)
                self.stack.append(self.pending)
                self.pending = None
            else:
                # 顶层 <DL> 或多余 <DL>：沿用当前文件夹，不新增层级
                self.stack.append(self.current)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "h3" and self.collecting == "folder":
            self.pending = Bookmark(name=self._text() or "未命名文件夹", source="html",
                                    date_added=self._ts(self.attrs))
            self.collecting = None
        elif tag == "a" and self.collecting == "site":
            url = html.unescape(self.attrs.get("href", "")).strip()
            if url:
                self.current.children.append(Bookmark(
                    name=self._text() or url, url=url, source="html",
                    date_added=self._ts(self.attrs),
                ))
                self.count += 1
            self.collecting = None
        elif tag == "dl":
            self._flush_pending()
            if len(self.stack) > 1:
                # 弹出的必须不是根：重复 <DL> 时栈里会有同一节点，故按内容判断
                self.stack.pop()
                while len(self.stack) > 1 and self.stack[-1] is self.stack[-2]:
                    self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self.collecting:
            self.buffer.append(data)

    def result(self) -> Bookmark:
        self._flush_pending()
        return self.root


def import_html(path: str | Path) -> tuple[Bookmark, int]:
    """解析 HTML 书签文件，返回 (书签树, 书签条数)。"""
    raw = Path(path).read_bytes()
    parser = _BookmarkHTMLParser()
    parser.feed(_decode(raw))
    parser.close()
    tree = parser.result()
    return tree, tree.count_sites()


def _decode(raw: bytes) -> str:
    """尽量正确地解码：先看 meta charset，再按常见编码尝试。"""
    # UTF-16 文件用 ascii-ignore 嗅探 meta 会失真，优先按 BOM 处理。
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    head = raw[:4096].decode("ascii", errors="ignore").lower()
    encoding = "utf-8"
    match = re.search(r'charset=["\']?([\w-]+)', head)
    if match:
        encoding = match.group(1)
    normalized = encoding.lower().replace("_", "-")
    if normalized in ("utf-16", "utf-16le", "utf-16be"):
        return raw.decode(normalized)
    for enc in (encoding, "utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------
# 过滤（导入时"选择部分书签"用）
# --------------------------------------------------------------------------
def filter_tree(root: Bookmark, keep_urls: set[str] | None = None,
                keep_folder_paths: set[tuple[str, ...]] | None = None,
                *, keep_site_ids: set[int] | None = None,
                keep_folder_ids: set[int] | None = None) -> Bookmark:
    """按勾选结果裁剪书签树。

    keep_urls: 需要保留的书签网址集合（None 表示全部保留）；
    keep_folder_paths: 需要整体保留的文件夹路径集合（如 ("书签栏","技术")）；
    keep_site_ids / keep_folder_ids: 以 ``id(node)`` 为身份的选择结果。

    以 URL 作身份时，同一个 URL 出现两次会被当成同一条（取消其中一个仍会因
    另一个被保留而带回来）；导入对话框改用 id 版本，导出/过滤仍可用 URL 版本，
    两个入口互不影响。
    """
    keep_urls = keep_urls or set()
    keep_folder_paths = keep_folder_paths or set()
    keep_site_ids = keep_site_ids or set()
    keep_folder_ids = keep_folder_ids or set()

    def folder_kept(node: Bookmark, path: tuple[str, ...]) -> bool:
        if keep_folder_ids and id(node) in keep_folder_ids:
            return True
        return bool(path) and path in keep_folder_paths

    def site_kept(node: Bookmark) -> bool:
        if keep_site_ids:
            return id(node) in keep_site_ids
        return node.url in keep_urls

    def visit(node: Bookmark, path: tuple[str, ...]) -> Bookmark | None:
        if node.is_folder:
            if folder_kept(node, path):
                return node.clone(True)          # 整个文件夹勾选：全量保留
            kept_children = []
            for child in node.children:
                kept = visit(child, path + (child.name,) if child.is_folder else path)
                if kept is not None:
                    kept_children.append(kept)
            if not kept_children:
                return None
            clone = Bookmark(name=node.name, source=node.source, date_added=node.date_added,
                             partition=node.partition)
            clone.children = kept_children
            return clone
        return node.clone(False) if site_kept(node) else None

    result = Bookmark(name=root.name, source=root.source, partition=root.partition)
    for child in root.children:
        kept = visit(child, (child.name,) if child.is_folder else ())
        if kept is not None:
            result.children.append(kept)
    return result


def chrome_style_json(root: Bookmark) -> dict:
    """导出成 Chromium 书签 JSON 结构（用于写入浏览器）。

    与旧实现的差异（P1-3/4/5）：
      * 时间戳改用 ``to_chrome_time``（Unix 秒 -> Chromium 微秒），旧代码把方向
        写反，写出的 date_added 是负数，Chrome 会显示乱时间；
      * 按 partition 把顶层节点分回 bookmark_bar / other / synced 三个内置根，
        不再把所有内容（含“移动设备书签”）塞进 bookmark_bar 并清空 synced；
      * 节点 id 统一重编号为整数字符串（根固定 1/2/3），避免 clone/merge 后
        出现重复 uuid；guid 缺失或重复时补一个新的；
      * 不再写 "checksum": ""。空字符串会被 Chrome 当作“校验和不匹配”，
        省略该键则走旧版兼容路径（Chrome 会接受不带 checksum 的文件）。
    """
    counter = [3]                       # 1/2/3 预留给三个根

    def next_id() -> str:
        counter[0] += 1
        return str(counter[0])

    seen_guids = {root.guid} if root.guid else set()

    def guid_of(node: Bookmark) -> str:
        guid = node.guid
        if not guid or guid in seen_guids:
            guid = uuid.uuid4().hex
        seen_guids.add(guid)
        return guid

    def node_to_dict(node: Bookmark) -> dict:
        added = node.date_added if node.date_added > 0 else int(time.time())
        data = {
            "date_added": to_chrome_time(added),
            "guid": guid_of(node),
            "id": next_id(),
            "name": node.name,
            "type": "folder" if node.is_folder else "url",
        }
        if node.is_folder:
            data["date_modified"] = to_chrome_time(node.date_modified or added)
            data["children"] = [node_to_dict(c) for c in node.children]
        else:
            data["url"] = node.url
        return data

    # 顶层节点按分区归位；分区根包装节点（“其他书签/移动设备书签”等）拆掉包装，
    # 把它的子项直接挂到对应内置根下，避免多出一层重复文件夹。
    buckets: dict[str, list[Bookmark]] = {"bookmark_bar": [], "other": [], "synced": []}
    for child in root.children:
        part, is_root_wrapper = _chromium_root_of(child)
        if is_root_wrapper:
            buckets[part].extend(child.children)
        else:
            buckets[part].append(child)

    def root_dict(key: str, children: list[Bookmark]) -> dict:
        name = (root.name if key == "bookmark_bar" else "") or _CHROMIUM_ROOT_NAMES[key]
        added = root.date_added if root.date_added > 0 else int(time.time())
        return {
            "children": [node_to_dict(c) for c in children],
            "date_added": to_chrome_time(added),
            "date_modified": to_chrome_time(root.date_modified or added),
            "guid": guid_of(root) if key == "bookmark_bar" else uuid.uuid4().hex,
            "id": _CHROMIUM_ROOT_IDS[key],
            "name": name,
            "type": "folder",
        }

    return {
        "roots": {key: root_dict(key, buckets[key])
                  for key in ("bookmark_bar", "other", "synced")},
        "version": 1,
    }


def from_chrome_json(data: dict, source: str = "") -> Bookmark:
    """把 Chromium 书签 JSON 转成书签树（各 root 合并到一个根下）。

    ``synced``（移动设备书签）以前被直接丢弃，导致“读取 -> 写回”一次就永久
    清空手机同步过来的书签；现在把它作为一个带 partition 标记的顶层节点保留，
    写回时再按 partition 送回原根。
    """
    def to_node(raw: dict) -> Bookmark:
        children = [to_node(c) for c in raw.get("children", [])]
        return Bookmark(
            name=raw.get("name", ""), url=raw.get("url", ""), children=children,
            date_added=int(chrome_time(raw.get("date_added"))),
            date_modified=int(chrome_time(raw.get("date_modified"))),
            guid=raw.get("guid", ""), source=source, id=raw.get("id", "") or "",
        )

    roots = data.get("roots", {})
    bar = roots.get("bookmark_bar")
    if bar:
        tree = to_node(bar)
        tree.name = tree.name or "书签栏"
    else:
        tree = Bookmark(name="书签栏", source=source)
    tree.partition = "bookmark_bar"

    for key, default_name in (("other", "其他书签"), ("synced", "移动设备书签")):
        block = roots.get(key)
        if not block or not block.get("children"):
            continue
        node = to_node(block)
        node.name = node.name or default_name
        node.partition = key
        tree.children.append(node)
    return tree


# Chromium 三个内置根：键 -> 固定 id / 默认名称
_CHROMIUM_ROOT_IDS = {"bookmark_bar": "1", "other": "2", "synced": "3"}
_CHROMIUM_ROOT_NAMES = {"bookmark_bar": "书签栏", "other": "其他书签",
                        "synced": "移动设备书签"}

# 分区键 -> Chromium 内置根。同时兼容 Firefox 的 menu/toolbar/unfiled/mobile，
# 这样“Firefox -> Chromium”导入也能落到正确的分区。
_PARTITION_TO_CHROMIUM_ROOT = {
    "bookmark_bar": "bookmark_bar", "toolbar": "bookmark_bar", "menu": "bookmark_bar",
    "other": "other", "unfiled": "other",
    "synced": "synced", "mobile": "synced",
}

# 根节点名称 -> Chromium 内置根（用户手动建的同名文件夹会被当作根包装层）
_CHROMIUM_ROOT_BY_NAME = {
    "书签栏": "bookmark_bar",
    "其他书签": "other", "未分类书签": "other",
    "移动设备书签": "synced", "移动书签": "synced",
}


def _chromium_root_of(node: Bookmark) -> tuple[str, bool]:
    """返回 (Chromium 根键, 该节点是否“根包装层”)。

    带 partition（由 from_chrome_json / read_firefox 标记）或名称恰为内置根名
    的节点，本身就是某个内置根，需要拆掉包装；其余节点作为普通内容写入
    bookmark_bar。
    """
    part = _PARTITION_TO_CHROMIUM_ROOT.get((node.partition or "").lower())
    if part:
        return part, True
    name = (node.name or "").strip()
    if name in _CHROMIUM_ROOT_BY_NAME:
        return _CHROMIUM_ROOT_BY_NAME[name], True
    return "bookmark_bar", False
