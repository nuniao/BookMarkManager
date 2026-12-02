# -*- coding: utf-8 -*-
"""新增功能逐项回归。

用法:
    python tools/check_features.py        # 跑全部
    python tools/check_features.py 1      # 只跑第 1 项

每项使用临时目录 / 合成数据，不写真实浏览器书签文件。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("BOOKMARK_NO_FAVICON", "1")

from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog  # noqa: E402

from core.model import Bookmark, make_root  # noqa: E402
import main as M  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
ok = 0
bad = 0


def check(label: str, cond: bool, extra: str = "") -> None:
    global ok, bad
    if cond:
        ok += 1
        print(f"  [PASS] {label}{(' — ' + extra) if extra else ''}")
    else:
        bad += 1
        print(f"  [FAIL] {label}{(' — ' + extra) if extra else ''}")


def _sample_trees():
    src = make_root("源")
    tech = Bookmark(name="技术")
    tech.children.extend([
        Bookmark(name="B", url="https://b.example/"),
        Bookmark(name="C", url="https://c.example/"),
        Bookmark(name="B 副本", url="https://b.example/"),
    ])
    src.children.extend([tech, Bookmark(name="A", url="https://a.example/")])

    dst = make_root("目标")
    dst_tech = Bookmark(name="技术")
    dst_tech.children.append(Bookmark(name="D", url="https://d.example/"))
    dst.children.extend([dst_tech, Bookmark(name="B", url="https://b.example/")])
    return src, dst


def test_f1() -> None:
    print("== F1 导入前差异预览与重复检测 ==")
    src, dst = _sample_trees()
    diff = M.MainWindow._import_diff(src, dst)
    check("新增 URL 集合正确", diff["added"] == {"https://a.example/", "https://c.example/"},
          str(sorted(diff["added"])))
    check("删除 URL 集合正确", diff["removed"] == {"https://d.example/"},
          str(sorted(diff["removed"])))
    check("重叠 URL 集合正确", diff["overlap"] == {"https://b.example/"},
          str(sorted(diff["overlap"])))
    check("源内重复 URL 被识别", diff["src_duplicates"] == {"https://b.example/"},
          str(sorted(diff["src_duplicates"])))
    check("同名文件夹被识别", diff["merged_folders"] == {"技术"},
          str(sorted(diff["merged_folders"])))

    captured: list[str] = []

    class FakeConfirm:
        def __init__(self, title, lines, keyword, danger=True, parent=None):
            captured.extend(lines)

        def exec(self):
            return QDialog.DialogCode.Accepted

    saved_confirm = M.DLG.ConfirmDialog
    saved_backup = M.browsers.backup_file
    saved_write = M.MainWindow._write_entry
    M.DLG.ConfirmDialog = FakeConfirm
    M.browsers.backup_file = lambda *_a, **_k: None
    M.MainWindow._write_entry = lambda self, dst_entry, tree: None
    try:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            win = M.MainWindow(auto_scan=False)
            win.backup_dir = root / "backups"
            profile = type("P", (), {
                "bookmark_file": root / "Bookmarks",
                "profile_dir": root,
                "profile_name": "Default",
            })()
            src_entry = M.BrowserEntry(name="源", color="#000", source="chrome",
                                       kind="chromium", tree=src, sites=src.count_sites())
            dst_entry = M.BrowserEntry(name="目标", color="#000", source="chrome",
                                       kind="chromium", profile=profile, tree=dst,
                                       readable=True, sites=dst.count_sites())
            win.entries = [src_entry, dst_entry]
            win._rebuild_browser_list()
            win._refresh_combos()

            captured.clear()
            win.rb_overwrite.setChecked(True)
            win._do_import(src_entry, dst_entry)
            text = "\n".join(captured)
            check("覆盖确认框显示差异预览", "差异预览（按 URL）" in text)
            check("覆盖确认框显示删除条目", "删除 1 条" in text and "https://d.example/" in text)
            check("覆盖确认框显示源内重复", "源内重复 URL 1 个" in text)

            # 第一次 _do_import 会把 dst_entry.tree 替换成写入树；恢复原目标再测追加分支。
            dst_entry.tree = dst
            captured.clear()
            win.rb_append.setChecked(True)
            win._do_import(src_entry, dst_entry)
            text = "\n".join(captured)
            check("追加确认框提示重复会并存", "重复（追加后会并存） 1 条" in text)
            check("追加确认框显示同名文件夹合并", "同名文件夹合并 1 个" in text)
            win.close()
    finally:
        M.DLG.ConfirmDialog = saved_confirm
        M.browsers.backup_file = saved_backup
        M.MainWindow._write_entry = saved_write


def test_f2() -> None:
    print("== F2 失效书签处理工作流 ==")
    tree = make_root("测试源")
    folder = Bookmark(name="常用")
    bad_node = Bookmark(name="坏链接", url="https://bad.example/")
    ok_node = Bookmark(name="好链接", url="https://ok.example/")
    folder.children.extend([bad_node, ok_node])
    tree.children.append(folder)

    win = M.MainWindow(auto_scan=False)
    entry = M.BrowserEntry(name="测试源", color="#000", source="chrome",
                           kind="chromium", tree=tree, sites=2, readable=True)
    win.entries = [entry]
    win.current = entry
    win._rebuild_browser_list()
    win._refresh_combos()
    win._check_results = {
        bad_node.url: M.validate.CheckResult(bad_node.url, "bad", "HTTP 404"),
        ok_node.url: M.validate.CheckResult(ok_node.url, "ok", "HTTP 200"),
    }
    check("失效结果集合正确", set(win._bad_check_results()) == {bad_node.url})

    win.filter_bad_bookmarks()
    check("一键筛选切换到失效状态", win.status_filter == "bad")

    win.archive_bad_bookmarks()
    archive = next((c for c in tree.children if c.is_folder and c.name == "失效归档"), None)
    check("创建失效归档文件夹", archive is not None)
    check("失效链接被移入归档", archive is not None and bad_node in archive.children)
    check("有效链接留在原文件夹", ok_node in folder.children and bad_node not in folder.children)
    check("归档后标记未写回修改", entry.dirty is True)

    with tempfile.TemporaryDirectory() as td:
        target = Path(td) / "bad.tsv"
        saved_dialog = QFileDialog.getSaveFileName
        QFileDialog.getSaveFileName = staticmethod(lambda *_a, **_k: (str(target), ""))
        try:
            win.export_bad_list()
        finally:
            QFileDialog.getSaveFileName = saved_dialog
        text = target.read_text(encoding="utf-8-sig")
        check("失效清单包含坏链接", bad_node.url in text and "HTTP 404" in text)
        check("失效清单不含有效链接", ok_node.url not in text)

    saved_check_many = M.validate.check_many
    captured: list[str] = []

    def fake_check_many(urls, **_kwargs):
        captured.extend(urls)
        return {}

    M.validate.check_many = fake_check_many
    try:
        win.recheck_bad_links()
        deadline = time.time() + 5
        while time.time() < deadline and win._checking:
            app.processEvents()
            time.sleep(0.02)
    finally:
        M.validate.check_many = saved_check_many
    check("重新校验只提交失效链接", captured == [bad_node.url], str(captured))
    win.close()


def test_f3() -> None:
    print("== F3 备份快照对比与一键回滚 ==")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        backup_dir = root / "backups"
        backup_dir.mkdir()

        def make_tree(urls):
            tree = make_root("书签栏")
            for url in urls:
                tree.children.append(Bookmark(name=url, url=url))
            return tree

        old_path = backup_dir / "old.bak"
        new_path = backup_dir / "new.bak"
        M.browsers.write_chromium(old_path, make_tree([
            "https://a.example/", "https://b.example/"]), "chrome")
        M.browsers.write_chromium(new_path, make_tree([
            "https://b.example/", "https://c.example/"]), "chrome")
        # 明确时间顺序：new 更新，保证列表首行是 new。
        now = time.time()
        os.utime(old_path, (now - 100, now - 100))
        os.utime(new_path, (now, now))

        dlg = M.DLG.BackupDialog(backup_dir, None)
        dlg.tree.topLevelItem(0).setSelected(True)
        dlg.tree.topLevelItem(1).setSelected(True)
        dlg._compare()
        check("双选后生成对比请求", dlg.compare_request == (old_path, new_path),
              str(dlg.compare_request))

        captured: list[tuple[set[str], set[str]]] = []

        class FakeCompare:
            def __init__(self, old_name, new_name, added, removed, parent=None):
                captured.append((set(added), set(removed)))

            def exec(self):
                return QDialog.DialogCode.Accepted

        saved_compare = M.DLG.BackupCompareDialog
        M.DLG.BackupCompareDialog = FakeCompare
        try:
            win = M.MainWindow(auto_scan=False)
            win.backup_dir = backup_dir
            win._show_backup_diff(old_path, new_path)
        finally:
            M.DLG.BackupCompareDialog = saved_compare
        check("快照差异新增集合正确",
              bool(captured) and captured[0][0] == {"https://c.example/"},
              str(captured[0][0]) if captured else "")
        check("快照差异删除集合正确",
              bool(captured) and captured[0][1] == {"https://a.example/"},
              str(captured[0][1]) if captured else "")

        # 一键回滚到选中备份：目标文件内容应被旧备份替换
        target = root / "Bookmarks"
        M.browsers.write_chromium(target, make_tree(["https://current.example/"]), "chrome")
        profile = type("P", (), {
            "bookmark_file": target, "profile_dir": root, "profile_name": "Default",
        })()
        entry = M.BrowserEntry(name="回滚目标", color="#000", source="chrome",
                               kind="chromium", profile=profile, readable=True)
        win.entries = [entry]
        win.current = entry
        win._rebuild_browser_list()
        win._refresh_combos()

        class FakeBackupDialog:
            def __init__(self, *_a, **_k):
                self.restore_target = old_path
                self.compare_request = None

            def exec(self):
                return QDialog.DialogCode.Accepted

        class FakeConfirmDialog:
            def __init__(self, *_a, **_k):
                pass

            def exec(self):
                return QDialog.DialogCode.Accepted

        saved_backup_dlg = M.DLG.BackupDialog
        saved_confirm = M.DLG.ConfirmDialog
        saved_backup_file = M.browsers.backup_file
        M.DLG.BackupDialog = FakeBackupDialog
        M.DLG.ConfirmDialog = FakeConfirmDialog
        M.browsers.backup_file = lambda *_a, **_k: None
        try:
            win.open_backups()
        finally:
            M.DLG.BackupDialog = saved_backup_dlg
            M.DLG.ConfirmDialog = saved_confirm
            M.browsers.backup_file = saved_backup_file
        restored_urls = {s.url for s in M.browsers.read_chromium(target).iter_sites()}
        check("一键回滚恢复旧快照内容",
              restored_urls == {"https://a.example/", "https://b.example/"},
              str(sorted(restored_urls)))
        win.close()


def test_f4() -> None:
    print("== F4 跨 Profile 全局搜索与路径筛选 ==")
    def make_entry(name, source, tree):
        return M.BrowserEntry(name=name, color="#000", source=source,
                              kind="chromium", tree=tree, readable=True,
                              sites=tree.count_sites(), folders=tree.count_folders())

    tree1 = make_root("源一")
    work1 = Bookmark(name="工作")
    work1.children.append(Bookmark(name="Python 官网", url="https://python.org/"))
    life1 = Bookmark(name="生活")
    old = Bookmark(name="旧新闻", url="https://old.example/")
    old.date_added = int(time.time()) - 100 * 86400
    life1.children.append(old)
    tree1.children.extend([work1, life1])

    tree2 = make_root("源二")
    work2 = Bookmark(name="工作")
    work2.children.append(Bookmark(name="Python 文档", url="https://docs.python.org/"))
    tree2.children.append(work2)

    win = M.MainWindow(auto_scan=False)
    win.entries = [make_entry("浏览器一", "chrome", tree1),
                   make_entry("浏览器二", "edge", tree2)]
    win.current = win.entries[0]
    win._rebuild_browser_list()
    win._refresh_combos()

    rows = win._global_search("python")
    check("跨 Profile 命中同名关键字", len(rows) == 2
          and {r["source"] for r in rows} == {"浏览器一", "浏览器二"},
          str([(r["source"], r["name"]) for r in rows]))
    check("结果带有文件夹路径", all(r["folder"] == "工作" for r in rows))
    check("文件夹路径筛选生效",
          [r["name"] for r in win._global_search("", "生活")] == ["旧新闻"])
    recent_names = [r["name"] for r in win._global_search("", "", 7)]
    check("时间范围筛选排除旧书签",
          recent_names == ["Python 官网", "Python 文档"], str(recent_names))

    dlg = M.DLG.GlobalSearchDialog(win._global_search, None)
    dlg.keyword.setText("python")
    dlg.search()
    check("全局搜索对话框填充结果", dlg.results.topLevelItemCount() == 2)
    check("结果计数标签同步", "找到 2 条" in dlg.count_label.text())
    dlg.close()
    win.close()


def test_f5() -> None:
    print("== F5 加密浏览器导出引导 ==")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        exported = root / "bookmarks_20261202.html"
        exported.write_text(
            "<!DOCTYPE NETSCAPE-Bookmark-file-1><dl><p>"
            '<DT><A HREF="https://exported.example/">导出书签</A></DL>',
            encoding="utf-8")
        profile = type("P", (), {
            "profile_dir": root, "profile_name": "Default",
            "bookmark_file": root / "Bookmarks_01",
        })()
        entry = M.BrowserEntry(name="搜狗高速浏览器", color="#000", source="sogou",
                               kind="chromium", profile=profile, encrypted=True,
                               readable=False, error="加密")
        win = M.MainWindow(auto_scan=False)
        win.entries = [entry]
        win.current = entry
        win._rebuild_browser_list()
        win._refresh_combos()

        found = win._find_exported_html(entry, roots=[root])
        check("检测到浏览器导出的 HTML", found == [exported], str(found))

        real_dlg = M.DLG.ExportGuideDialog(entry.name, found, None)
        real_dlg.candidate_list.setCurrentRow(0)
        check("引导对话框列出候选文件", real_dlg.candidate_list.count() == 1)
        check("引导对话框返回选中路径", real_dlg.selected_path() == exported)
        real_dlg.close()

        captured: list[Path] = []

        class FakeGuide:
            def __init__(self, browser_name, candidates, parent=None):
                self.candidates = candidates

            def exec(self):
                return QDialog.DialogCode.Accepted

            def selected_path(self):
                return self.candidates[0] if self.candidates else None

        saved_guide = M.DLG.ExportGuideDialog
        saved_import = win.import_html
        M.DLG.ExportGuideDialog = FakeGuide
        win.import_html = lambda path: captured.append(Path(path))
        try:
            win.guide_encrypted_export(roots=[root])
        finally:
            M.DLG.ExportGuideDialog = saved_guide
            win.import_html = saved_import
        check("引导后直接转入 HTML 导入", captured == [exported], str(captured))
        win.close()


TESTS = {1: test_f1, 2: test_f2, 3: test_f3, 4: test_f4, 5: test_f5}

if __name__ == "__main__":
    wanted = [int(a) for a in sys.argv[1:]] or sorted(TESTS)
    for number in wanted:
        TESTS[number]()
    print(f"\n结果：PASS {ok} / FAIL {bad}")
    sys.exit(0 if bad == 0 else 1)
