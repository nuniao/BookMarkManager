# -*- coding: utf-8 -*-
"""阶段一功能校验：读取真实浏览器 → 导出 HTML → 校验 → 备份与写回（用副本，不动真文件）。

用法: python tools/check_write.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))

from core import browsers, html_io  # noqa: E402
from core.model import make_root  # noqa: E402

WORK = ROOT / "_selftest" / "write"
BACKUP = ROOT / "_selftest" / "backups"


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    BACKUP.mkdir(parents=True, exist_ok=True)

    hits = browsers.scan(stats=True, include_encrypted=True)
    readable = [p for h in hits for p in h.profiles if p.readable]
    if not readable:
        print("本机没有可读书签源，跳过写回测试")
        return 0
    prof = readable[0]
    print(f"使用真实书签源：{prof.bookmark_file}")

    tree = browsers.read_profile(prof)
    print(f"读取：{tree.count_sites()} 条书签 / {tree.count_folders()} 个文件夹")

    # 1) 导出 HTML 并回读
    html_path = WORK / "export.html"
    exported = html_io.export_html(tree, html_path)
    back, count = html_io.import_html(html_path)
    ok_export = (exported == tree.count_sites() and count == tree.count_sites())
    print(f"导出 {exported} 条 -> HTML 回读 {count} 条：{'一致' if ok_export else '不一致!'}")
    assert ok_export, "HTML 导出/回读条数不一致"

    # 2) 复制一份书签文件，模拟"目标浏览器"并写入
    fake_profile = WORK / "Default"
    fake_profile.mkdir(parents=True, exist_ok=True)
    fake = fake_profile / "Bookmarks"
    shutil.copy2(prof.bookmark_file, fake)
    print(f"已复制书签文件作为测试目标：{fake}")

    backup = browsers.backup_file(fake, BACKUP)
    print(f"备份到：{backup.name}（{backup.stat().st_size / 1024:.1f} KB）")
    assert backup.exists() and backup.stat().st_size > 0

    # 覆盖导入：清空成空树再写入
    empty = make_root("书签栏")
    browsers.write_chromium(fake, empty, prof.spec.key)
    after_clear = browsers.read_chromium(fake, prof.spec.key)
    print(f"写入空树后：{after_clear.count_sites()} 条（应为 0）")
    assert after_clear.count_sites() == 0

    # 追加导入：写入原书签
    browsers.write_chromium(fake, tree, prof.spec.key)
    restored = browsers.read_chromium(fake, prof.spec.key)
    print(f"写回原树后：{restored.count_sites()} 条（应为 {tree.count_sites()}）")
    assert restored.count_sites() == tree.count_sites(), "写回后条数不一致"

    urls_a = sorted(s.url for s in tree.iter_sites())
    urls_b = sorted(s.url for s in restored.iter_sites())
    print(f"网址集合一致：{urls_a == urls_b}")
    assert urls_a == urls_b

    # 2b) 时间戳往返：Chromium 微秒与 Unix 秒的换算必须可逆（曾经写反方向）
    src_times = {s.url: s.date_added for s in tree.iter_sites() if s.date_added > 0}
    drift = [s.url for s in restored.iter_sites()
             if s.url in src_times and abs(s.date_added - src_times[s.url]) > 2]
    print(f"时间戳往返一致：{not drift}（检查 {len(src_times)} 条）")
    assert not drift, f"时间戳不一致：{drift[:3]}"

    # 2c) 写出的 id 必须唯一且为整数字符串（Chrome 不接受重复 id）
    ids = []

    def collect(node: dict) -> None:
        ids.append(node.get("id"))
        for child in node.get("children", []) or []:
            collect(child)

    data = json.loads(fake.read_text(encoding="utf-8"))
    for root in data["roots"].values():
        collect(root)
    print(f"节点 id 唯一且为整数：{len(ids) == len(set(ids)) and all(str(i).isdigit() for i in ids)}")
    assert len(ids) == len(set(ids)) and all(str(i).isdigit() for i in ids)
    assert "checksum" not in data, "不应写出空 checksum（Chrome 会判为校验失败）"

    # 3) 追加合并逻辑
    extra = make_root("书签栏")
    extra.children.append(_site("测试新增书签", "https://example.com/new"))
    merged = restored.clone(True)
    merged.merge(extra)
    print(f"追加合并后：{merged.count_sites()} 条（应为 {tree.count_sites() + 1}）")
    assert merged.count_sites() == tree.count_sites() + 1

    # 4) 从备份恢复
    shutil.copy2(backup, fake)
    from_backup = browsers.read_chromium(fake, prof.spec.key)
    print(f"从备份恢复：{from_backup.count_sites()} 条（应为 {tree.count_sites()}）")
    assert from_backup.count_sites() == tree.count_sites()

    # 5) JSON 结构校验
    data = json.loads(fake.read_text(encoding="utf-8"))
    assert "roots" in data and "bookmark_bar" in data["roots"]
    print("写出的文件结构合法（Chromium roots/bookmark_bar）")

    print("\n✅ 阶段一：读取 / 导出 / 导入 / 覆盖 / 追加 / 备份恢复 全部通过")
    print("（全程只操作副本，真实浏览器书签文件未被修改）")
    return 0


def _site(name: str, url: str):
    from core.model import Bookmark
    return Bookmark(name=name, url=url)


if __name__ == "__main__":
    sys.exit(main())
