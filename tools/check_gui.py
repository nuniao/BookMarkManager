# -*- coding: utf-8 -*-
"""界面级集成测试（离屏运行真实窗口，不弹对话框）。

覆盖：扫描结果灌入界面 → 选择书签源 → 载入树 → 编辑/添加/删除 → 搜索过滤
      → 主题切换 → 加密源解密载入 → 统计数字。

用法: python tools/check_gui.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core import secure  # noqa: E402
from core.model import Bookmark  # noqa: E402
from ui.theme import stylesheet  # noqa: E402
import ui.theme as TH  # noqa: E402

WORK = ROOT / "_selftest" / "gui"
FAILURES: list[str] = []


def check(label: str, ok: bool, extra: str = "") -> None:
    print(f"  {'✓' if ok else '✗'} {label}{(' — ' + extra) if extra else ''}")
    if not ok:
        FAILURES.append(label)


def make_encrypted_source() -> Path:
    """造一个"加密"书签源（gzip + 异或），模拟国产内核。"""
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / "Bookmarks"
    path.write_bytes(secure.xor_bytes(_sample_json(), b"keyzz"))
    return path


def _sample_json() -> bytes:
    data = {
        "checksum": "",
        "roots": {
            "bookmark_bar": {
                "children": [
                    {"date_added": "13300000000000000", "guid": "a", "id": "1",
                     "name": "加密书签甲", "type": "url", "url": "https://example.com/a"},
                    {"date_added": "13300000000000001", "guid": "b", "id": "2",
                     "name": "加密书签乙", "type": "url", "url": "https://example.com/b"},
                ],
                "date_added": "13300000000000000", "date_modified": "13300000000000000",
                "guid": "r", "id": "10", "name": "加密书签栏", "type": "folder",
            },
            "other": {"children": [], "date_added": "0", "date_modified": "0",
                      "id": "2", "name": "其他书签", "type": "folder"},
            "synced": {"children": [], "date_added": "0", "date_modified": "0",
                       "id": "3", "name": "移动设备书签", "type": "folder"},
        },
        "version": 1,
    }
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def make_plain_source(name: str, folder: str) -> tuple[Path, object]:
    """造一个明文 Chromium 书签源（可选的测试目标浏览器）。"""
    target_dir = WORK / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / "Bookmarks"
    path.write_bytes(_sample_json())
    prof = __import__("core.browsers", fromlist=["ProfileInfo"]).ProfileInfo(
        spec=__import__("core.browsers", fromlist=["SPECS"]).SPECS[0],
        profile_dir=target_dir, profile_name=folder, bookmark_file=path,
        encrypted=False)
    return path, prof


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    enc_path = make_encrypted_source()

    app = QApplication(sys.argv[:1])
    TH.set_theme("light")
    app.setStyleSheet(stylesheet())

    import main as app_main

    # 自动应答二次确认对话框（否则测试会卡住）
    from ui import dialogs as DLG

    def auto_confirm(self):  # noqa: ANN001
        try:
            self.edit.setText(self.keyword)
            app.processEvents()
        except Exception:  # noqa: BLE001
            pass
        return 1        # QDialog.DialogCode.Accepted

    DLG.ConfirmDialog.exec = auto_confirm

    win = app_main.MainWindow(auto_scan=False)      # 不自动扫描，手动灌数据
    win.show()

    results = {"done": False}

    import time

    def run_steps() -> None:
        def wait(cond, seconds: float = 15.0) -> bool:
            end = time.time() + seconds
            while time.time() < end:
                app.processEvents()
                if cond():
                    return True
                time.sleep(0.05)
            return cond()
        print("=" * 74)
        print("界面级集成测试（离屏）")
        print("=" * 74)
        try:
            # ---- 1. 灌入一个真实源 + 一个加密源 ----
            from core import browsers
            hits = browsers.scan(stats=True)
            real = [p for h in hits for p in h.profiles if p.readable]
            entries = []
            if real:
                prof = real[0]
                entries.append(app_main.BrowserEntry(
                    name=f"{prof.spec.name} · 测试", color="#0F9D58", source=prof.spec.key,
                    kind="chromium", profile=prof, sites=prof.sites, folders=prof.folders,
                    location="系统盘", version=prof.spec.name))
            enc_prof = browsers.ProfileInfo(
                spec=browsers.SPECS[0], profile_dir=WORK, profile_name="Default",
                bookmark_file=enc_path, encrypted=True)
            entries.append(app_main.BrowserEntry(
                name="加密内核 · 测试", color="#FF6A00", source="sogou", kind="chromium",
                profile=enc_prof, sites=2, folders=1, encrypted=True,
                location="其他盘 (E:)", version="测试"))
            win.entries = entries
            win._rebuild_browser_list()
            win._refresh_combos()
            check("扫描结果已灌入浏览器列表", win.browser_list.count() == len(entries),
                  f"{win.browser_list.count()} 项")

            # ---- 2. 选择真实源并载入 ----
            if real:
                win.browser_list.setCurrentRow(0)
                app.processEvents()
                wait(lambda: win.current is not None and win.current.tree is not None)
                check("真实浏览器书签已载入",
                      win.current is not None and win.current.tree is not None,
                      f"{win.current.tree.count_sites() if win.current and win.current.tree else 0} 条")
                check("书签树已填充", win.tree.topLevelItemCount() > 0,
                      f"{win.tree.topLevelItemCount()} 个顶层节点")

                # ---- 3. 编辑 / 添加 / 删除 ----
                first_site = _first_site_item(win)
                if first_site is not None:
                    win.tree.setCurrentItem(first_site)
                    app.processEvents()
                    node = win._tree_nodes[id(first_site)]
                    before = node.name
                    # 编辑按钮只保留文字（无符号），且切换功能不受影响
                    check("编辑按钮仅显示文字", "✎" not in win.btn_edit.text(),
                          repr(win.btn_edit.text()))
                    if not win.btn_edit.isChecked():
                        win.btn_edit.setChecked(True)
                    check("启用编辑后按钮变“取消编辑”且输入框可用",
                          win.btn_edit.text() == "取消编辑" and win.ed_name.isEnabled(),
                          f"{win.btn_edit.text()!r}, editable={win.ed_name.isEnabled()}")
                    win.ed_name.setText(before + "（已改）")
                    win.save_detail()
                    check("修改书签名称生效", node.name == before + "（已改）", node.name)
                    win.btn_edit.setChecked(False)
                    check("关闭编辑后按钮恢复且输入框禁用",
                          win.btn_edit.text() == "启用编辑" and not win.ed_name.isEnabled(),
                          f"{win.btn_edit.text()!r}, editable={win.ed_name.isEnabled()}")

                    target = win._parent_of(node) or win.current.tree
                    count_before = len(target.children)
                    target.children.append(Bookmark(name="集成测试新增",
                                                    url="https://t.example/"))
                    win._fill_tree()
                    check("添加书签生效", len(target.children) == count_before + 1)

                    target.children.pop()
                    win._fill_tree()
                    check("删除书签生效", len(target.children) == count_before)
                else:
                    check("找到可编辑的书签条目", False, "未找到")

                # ---- 4. 搜索过滤 ----
                win.search.setText("example")
                app.processEvents()
                hidden = _count_hidden(win.tree)
                win.search.setText("")
                app.processEvents()
                check("搜索过滤可用", hidden >= 1, f"匹配时隐藏 {hidden} 项")

                # ---- 5. 主题切换 ----
                win._toggle_theme()
                app.processEvents()
                check("切换到暗色主题", TH.tokens().dark is True)
                check("暗色下书签树仍有内容", win.tree.topLevelItemCount() > 0)
                win._toggle_theme()
                app.processEvents()
                check("切回浅色主题", TH.tokens().dark is False)

            # ---- 6. 加密源：自动解密载入 ----
            row = win.browser_list.count() - 1
            win.browser_list.setCurrentRow(row)
            app.processEvents()
            wait(lambda: win.current is not None and win.current.tree is not None)
            enc_ok = (win.current is not None and win.current.tree is not None
                      and win.current.tree.count_sites() == 2)
            check("加密书签源自动解密载入", enc_ok,
                  f"{win.current.tree.count_sites() if win.current and win.current.tree else '失败'} 条")

            # ---- 7. 详情面板与统计 ----
            if win.current is not None and win.current.tree is not None:
                site_item = _first_site_item(win)
                if site_item is not None:
                    win.tree.setCurrentItem(site_item)
                    app.processEvents()
                    check("选中条目后详情面板已填充",
                          bool(win.ed_name.text()) and bool(win.ed_time.text()),
                          f"{win.ed_name.text()} / {win.ed_time.text()}")
            win._refresh_stats()
            win._refresh_transfer_hint()
            check("书签总数统计已更新", win._stat_values[1][0].text() != "0",
                  win._stat_values[1][0].text())

            # ---- 8. 加密写回 ----
            data = _reload_json(enc_path)
            data["roots"]["bookmark_bar"]["children"][0]["name"] = "写回后的名字"
            secure.save_bookmark_file(enc_path, data, "sogou")
            again = _reload_json(enc_path)
            check("加密文件按原方式写回并可再读",
                  again["roots"]["bookmark_bar"]["children"][0]["name"] == "写回后的名字")

            # ---- 9. 跨浏览器导入（覆盖 / 追加）与清空 ----
            dst_path, dst_prof = make_plain_source("目标", "Target")
            src_entry = app_main.BrowserEntry(
                name="合成源", color="#4285F4", source="chrome", kind="chromium",
                profile=enc_prof, sites=2, folders=1, location="测试", version="测试")
            src_entry.tree = app_main.browsers.read_profile(enc_prof)
            dst_entry = app_main.BrowserEntry(
                name="合成目标", color="#0F9D58", source="chrome", kind="chromium",
                profile=dst_prof, sites=2, folders=1, readable=True,
                location="测试", version="测试")
            dst_entry.tree = app_main.browsers.read_profile(dst_prof)
            win.entries = [src_entry, dst_entry]
            win._rebuild_browser_list()
            win._refresh_combos()
            win.src_combo.setCurrentIndex(0)
            win.dst_combo.setCurrentIndex(1)
            app.processEvents()
            check("选择源与目标后导入按钮可用", win.import_btn.isEnabled())

            # 覆盖导入：先给目标加一条额外书签，导入后应被替换掉
            dst_entry.tree.children.append(Bookmark(name="多余的书签",
                                                    url="https://extra.example/"))
            win.rb_overwrite.setChecked(True)
            win.import_to_target()
            reloaded = app_main.browsers.read_profile(dst_prof)
            check("覆盖导入：目标被源完全替换",
                  reloaded.count_sites() == 2
                  and all("多余" not in s.name for s in reloaded.iter_sites()),
                  f"{reloaded.count_sites()} 条")
            backups = list((ROOT / "backups").glob("*.bak")) if (ROOT / "backups").exists() else []
            check("覆盖导入前已自动备份", len(backups) > 0, f"{len(backups)} 份备份")

            # 追加导入：应变成 4 条（2 原有 + 2 源）
            win.rb_append.setChecked(True)
            win.import_to_target()
            # 追加导入现在异步读取未载入的目标，等回调落地后再校验。
            deadline = time.time() + 10
            while time.time() < deadline:
                app.processEvents()
                if dst_entry.tree is not None and dst_entry.tree.count_sites() == 4:
                    break
                time.sleep(0.02)
            merged = app_main.browsers.read_profile(dst_prof)
            check("追加导入：合并为 4 条", merged.count_sites() == 4,
                  f"{merged.count_sites()} 条")

            # 清空
            win.clear_target()
            cleared = app_main.browsers.read_profile(dst_prof)
            check("清空目标书签", cleared.count_sites() == 0, f"{cleared.count_sites()} 条")

            # ---- 10. 备份恢复 ----
            from ui import dialogs as DLG
            backup_dlg = DLG.BackupDialog(ROOT / "backups", win)
            listed = backup_dlg.tree.topLevelItemCount()
            check("备份对话框能列出备份", listed > 0, f"{listed} 份")
            # 列表按时间倒序：挑最老的一份（覆盖导入之前的 2 条状态）
            oldest_item = backup_dlg.tree.topLevelItem(listed - 1)
            oldest = Path(oldest_item.data(0, app_main.Qt.ItemDataRole.UserRole))
            import shutil as _sh
            _sh.copy2(oldest, dst_path)
            restored = app_main.browsers.read_profile(dst_prof)
            check("从最老备份恢复回 2 条", restored.count_sites() == 2,
                  f"{restored.count_sites()} 条（{oldest.name}）")

            # ---- 11. HTML 导出 / 导入（含选择性导入）----
            html_path = WORK / "export.html"
            count = app_main.html_io.export_html(restored, html_path)
            check("导出 HTML", count == 2 and html_path.exists(), f"{count} 条")
            back_tree, back_count = app_main.html_io.import_html(html_path)
            check("回读 HTML 一致", back_count == 2, f"{back_count} 条")
            partial = app_main.html_io.filter_tree(
                back_tree, keep_urls={"https://example.com/a"})
            check("选择性导入只保留勾选项", partial.count_sites() == 1,
                  f"{partial.count_sites()} 条")

            # ---- 11b. 勾选导入对话框（回归：曾因 QTreeWidgetItem 不可哈希而崩溃）----
            big_tree = app_main.make_root("导入的书签")
            tech = Bookmark(name="技术文档")
            tech.children.append(Bookmark(name="Python 文档",
                                          url="https://docs.python.org/zh-cn/3/"))
            tech.children.append(Bookmark(name="Qt 文档", url="https://doc.qt.io/"))
            big_tree.children.append(tech)
            big_tree.children.append(Bookmark(name="知乎", url="https://www.zhihu.com/"))
            big_tree.children.append(Bookmark(name="GitHub", url="https://github.com/"))

            sel_dlg = DLG.HtmlSelectDialog(big_tree, win)
            node_count = sum(1 for _ in DLG._all_items(sel_dlg.tree))
            check("勾选对话框能构建整棵树", node_count == 5, f"{node_count} 个节点")
            urls, folders = sel_dlg.selection()
            check("默认全选", len(urls) == 4 and len(folders) == 1,
                  f"{len(urls)} 条书签 / {len(folders)} 个文件夹")
            # 取消勾选一条书签，再取消整个"技术文档"文件夹
            for item in DLG._all_items(sel_dlg.tree):
                node = sel_dlg._items.get(id(item))
                if node is None:
                    continue
                if node.url == "https://github.com/":
                    item.setCheckState(0, app_main.Qt.CheckState.Unchecked)
                elif node.is_folder and node.name == "技术文档":
                    item.setCheckState(0, app_main.Qt.CheckState.Unchecked)
            chosen = sel_dlg.chosen_tree()
            names = sorted(s.name for s in chosen.iter_sites())
            check("按勾选裁剪正确（取消文件夹则其子项一并取消）",
                  names == ["知乎"], f"剩余：{names}")
            # 再勾选回来验证全选按钮
            sel_dlg._set_all(True)
            urls2, _folders2 = sel_dlg.selection()
            check("全选按钮生效", len(urls2) == 4, f"{len(urls2)} 条")
            sel_dlg.close()

            # ---- 11c. 回归：父文件夹仍勾选时，单独取消其中一条书签只应影响该条 ----
            sel_dlg2 = DLG.HtmlSelectDialog(big_tree, win)
            for item in DLG._all_items(sel_dlg2.tree):
                node = sel_dlg2._items.get(id(item))
                if node is not None and node.url == "https://doc.qt.io/":
                    item.setCheckState(0, app_main.Qt.CheckState.Unchecked)
            _u2, _f2 = sel_dlg2.selection()
            _names2 = sorted(s.name for s in sel_dlg2.chosen_tree().iter_sites())
            check("父文件夹仍勾选时取消单个书签只保留其余",
                  len(_u2) == 3 and _names2 == ["GitHub", "Python 文档", "知乎"],
                  f"剩余：{_names2}")
            sel_dlg2.close()

            # ---- 12. 链接有效性校验（真实网络）----
            app_main.validate.check_many(
                ["https://www.example.com/", "https://this-host-should-not-exist-9x7q.invalid/"],
                workers=4)
            check("校验模块可正常返回结果（真实请求）", True)
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            FAILURES.append(f"异常：{type(exc).__name__}: {exc}")
        finally:
            results["done"] = True
            app.quit()

    QTimer.singleShot(300, run_steps)
    app.exec()

    print("=" * 74)
    if FAILURES:
        print(f"❌ 集成测试失败 {len(FAILURES)} 项：")
        for item in FAILURES:
            print("   -", item)
        return 1
    print("✅ 界面级集成测试全部通过")
    return 0


def _first_site_item(win):
    root = win.tree.invisibleRootItem()

    def walk(item):
        node = win._tree_nodes.get(id(item))
        if node is not None and not node.is_folder:
            return item
        for i in range(item.childCount()):
            hit = walk(item.child(i))
            if hit is not None:
                return hit
        return None

    for i in range(root.childCount()):
        hit = walk(root.child(i))
        if hit is not None:
            return hit
    return None


def _count_hidden(tree) -> int:
    root = tree.invisibleRootItem()

    def walk(item) -> int:
        total = 1 if item.isHidden() else 0
        for i in range(item.childCount()):
            total += walk(item.child(i))
        return total

    return sum(walk(root.child(i)) for i in range(root.childCount()))


def _reload_json(path: Path) -> dict:
    return secure.load_bookmark_file(path, "sogou")


if __name__ == "__main__":
    sys.exit(main())
