# -*- coding: utf-8 -*-
"""阶段一自检：扫描本机浏览器，并做 HTML 导出/导入往返验证。

用法: python tools/check_core.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))

from core import browsers, html_io  # noqa: E402

TMP = ROOT / "_selftest"
TMP.mkdir(exist_ok=True)


def show_scan() -> None:
    print("=" * 78)
    print("扫描本机浏览器…")
    print("=" * 78)
    hits = browsers.scan(stats=True, include_encrypted=True)
    if not hits:
        print("未发现任何浏览器书签（可能是全新环境或全部为加密内核）")
        return
    total_sites = total_folders = 0
    for hit in hits:
        flag = "🔒" if hit.spec.encrypted else "  "
        print(f"\n[{hit.spec.name}] {flag}  {hit.user_data}")
        for prof in hit.profiles:
            state = "可读" if prof.readable else "不可读"
            extra = f"  ({prof.error})" if prof.error else ""
            print(f"    - {prof.profile_name:22s} {prof.sites:6d} 书签 / "
                  f"{prof.folders:3d} 文件夹  [{state}] "
                  f"{'加密' if prof.encrypted else '明文'}{extra}")
            print(f"      {prof.bookmark_file}")
            if prof.readable:
                total_sites += prof.sites
                total_folders += prof.folders
    print(f"\n合计：{len(hits)} 个浏览器安装，{total_sites} 条书签，{total_folders} 个文件夹")

    # 回归检查：非标准书签文件名（如搜狗的 Bookmarks_01）必须能被发现
    print("\n--- 非标准书签文件名的识别回归检查 ---")
    from core.browsers import BOOKMARK_PATTERNS, magic_hint
    print(f"  通配候选：{', '.join(BOOKMARK_PATTERNS)}")
    found_odd = []
    for hit in hits:
        for prof in hit.profiles:
            name = prof.bookmark_file.name
            if name not in ("Bookmarks", "places.sqlite"):
                found_odd.append(f"{hit.spec.name} → {name}"
                                 + (f"（{magic_hint(prof.bookmark_file)}）"
                                    if magic_hint(prof.bookmark_file) else ""))
    if found_odd:
        for item in found_odd:
            print(f"  ✓ 已识别非标准文件：{item}")
    else:
        print("  · 本机没有非标准命名的书签文件（无法在此验证，逻辑已就位）")

    # 回归检查：私有加密格式必须给出可读说明，而不是笼统报错
    for hit in hits:
        for prof in hit.profiles:
            if prof.encrypted and not prof.readable and prof.error:
                assert "解密" in prof.error or "格式" in prof.error, \
                    f"加密文件的错误说明不够清楚：{prof.error}"
    print("  ✓ 加密/私有格式均带有可读说明")


def show_html_roundtrip() -> None:
    print("\n" + "=" * 78)
    print("HTML 导出 / 导入往返验证")
    print("=" * 78)
    sample = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
    <DT><H3 ADD_DATE="1700000000">书签栏</H3>
    <DL><p>
        <DT><A HREF="https://www.zhihu.com/" ADD_DATE="1700000001">知乎 &amp; 问答</A>
        <DT><A HREF="https://github.com/" ADD_DATE="1700000002">GitHub</A>
        <DT><H3 ADD_DATE="1700000003">技术文档</H3>
        <DL><p>
            <DT><A HREF="https://docs.python.org/zh-cn/3/" ADD_DATE="1700000004">Python 文档</A>
            <DT><A HREF="https://doc.qt.io/qtforpython-6/" ADD_DATE="1700000005">Qt for Python</A>
        </DL><p>
        <DT><H3 ADD_DATE="1700000006">空文件夹</H3>
        <DT><A HREF="https://arxiv.org/" ADD_DATE="1700000007">arXiv</A>
    </DL><p>
</DL><p>
"""
    with _tmpdir() as tmp:
        src = Path(tmp) / "in.html"
        out = Path(tmp) / "out.html"
        src.write_text(sample, encoding="utf-8")

        tree, count = html_io.import_html(src)
        print(f"导入：{count} 条书签，结构如下：")
        for depth, is_folder, name, url in tree.to_lines():
            kind = "📁" if is_folder else "  "
            print(f"  {'    ' * depth}{kind} {name}  {url}")
        assert count == 5, f"应导入 5 条，实际 {count}"

        exported = html_io.export_html(tree, out, title="测试导出")
        print(f"\n导出：{exported} 条 -> {out}")
        print("导出文件片段：")
        for line in out.read_text(encoding="utf-8").splitlines()[6:14]:
            print("   ", line)

        tree2, count2 = html_io.import_html(out)
        print(f"\n再导入：{count2} 条")
        assert count2 == count, f"往返后条数不一致：{count} -> {count2}"
        urls1 = sorted(s.url for s in tree.iter_sites())
        urls2 = sorted(s.url for s in tree2.iter_sites())
        assert urls1 == urls2, "往返后网址集合不一致"
        names1 = sorted(s.name for s in tree.iter_sites())
        names2 = sorted(s.name for s in tree2.iter_sites())
        assert names1 == names2, f"往返后名称不一致：{names1} vs {names2}"
        folders1 = sorted(f.name for f in _folders(tree))
        folders2 = sorted(f.name for f in _folders(tree2))
        assert folders1 == folders2, f"往返后文件夹不一致：{folders1} vs {folders2}"
        print("✅ 往返一致：书签、名称、文件夹结构全部匹配")

        # 部分导入（过滤）验证
        keep = {"https://github.com/", "https://arxiv.org/"}
        part = html_io.filter_tree(tree, keep_urls=keep)
        print(f"\n部分导入（勾选 2 条）：得到 {part.count_sites()} 条 -> "
              f"{[s.name for s in part.iter_sites()]}")
        assert part.count_sites() == 2

        # 整文件夹保留
        part2 = html_io.filter_tree(tree, keep_folder_paths={("书签栏", "技术文档")})
        print(f"整文件夹保留（技术文档）：{part2.count_sites()} 条 -> "
              f"{[s.name for s in part2.iter_sites()]}")
        assert part2.count_sites() == 2
        print("✅ 选择性导入（单条 + 整文件夹）均正常")


def _folders(node):
    if node.is_folder:
        yield node
    for child in node.children:
        yield from _folders(child)


class _tmpdir:
    """在工作区内建临时目录（沙箱下系统临时目录不可写）。"""

    def __init__(self) -> None:
        import uuid
        self.path = TMP / uuid.uuid4().hex[:8]

    def __enter__(self) -> Path:
        self.path.mkdir(parents=True, exist_ok=True)
        return self.path

    def __exit__(self, *exc) -> None:
        import shutil
        shutil.rmtree(self.path, ignore_errors=True)


if __name__ == "__main__":
    show_scan()
    show_html_roundtrip()
    print("\n阶段一内核自检完成")
