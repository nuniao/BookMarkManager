# -*- coding: utf-8 -*-
"""数据安全修复的专项回归（对应 2026-12-02 的代码审查问题清单）。

覆盖：Chromium 时间戳 / synced 分区 / id 重编号、Firefox 写回保留历史与标签、
加密写回拒绝明文降级、xor 性能、favicon 不外泄、URL 白名单、追加导入不覆盖、
清空与备份恢复的状态同步、编辑防环、重扫确认、favicon 懒加载、异步 HTML 导入。

用法: python tools/check_fixes.py
全部使用临时文件 / 合成数据，不触碰真实浏览器书签。
"""
from __future__ import annotations

import json
import os
import sqlite3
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

from core import browsers, favicon, html_io, secure, validate  # noqa: E402
from core.model import Bookmark, make_root  # noqa: E402

ok = 0
bad = 0


def check(label: str, cond: bool, extra: str = "") -> None:
    global ok, bad
    if cond:
        ok += 1
        print(f"  [PASS] {label} {extra}")
    else:
        bad += 1
        print(f"  [FAIL] {label} {extra}")


# ---------------------------------------------------------------- P1-3/4/5
print("== P1-3/4/5 Chromium 写回：时间戳 / synced / id ==")
now = int(time.time())
data = {
    "roots": {
        "bookmark_bar": {"name": "书签栏", "type": "folder", "id": "1", "date_added": "0",
                         "children": [{"name": "A", "type": "url", "id": "10",
                                       "url": "https://a.example/",
                                       "date_added": str((now + 11644473600) * 1_000_000)}]},
        "other": {"name": "其他书签", "type": "folder", "id": "2", "children": [
            {"name": "O", "type": "url", "id": "11", "url": "https://o.example/"}]},
        "synced": {"name": "移动设备书签", "type": "folder", "id": "3", "children": [
            {"name": "M", "type": "url", "id": "12", "url": "https://m.example/"}]},
    },
    "version": 1,
}
tree = html_io.from_chrome_json(data, "chrome")
urls = {s.url for s in tree.iter_sites()}
check("synced 移动设备书签被读取", "https://m.example/" in urls, str(sorted(urls)))

out = html_io.chrome_style_json(tree)
bar = out["roots"]["bookmark_bar"]
other = out["roots"]["other"]
synced = out["roots"]["synced"]
check("三个内置根都有内容", len(bar["children"]) == 1
      and len(other["children"]) == 1 and len(synced["children"]) == 1,
      f"{len(bar['children'])}/{len(other['children'])}/{len(synced['children'])}")
check("不再写空 checksum", "checksum" not in out)
check("根 id 固定 1/2/3", (bar["id"], other["id"], synced["id"]) == ("1", "2", "3"))
ids: list[str] = []


def collect(node: dict) -> None:
    ids.append(node.get("id"))
    for child in node.get("children", []) or []:
        collect(child)


for root in out["roots"].values():
    collect(root)
check("所有 id 唯一", len(ids) == len(set(ids)), f"{len(ids)} 个 id")
check("id 均为整数字符串", all(str(i).isdigit() for i in ids), str(ids))

raw_added = int(bar["children"][0]["date_added"])
expect_added = int((now + 11644473600) * 1_000_000)
check("date_added 单位正确（Chromium 微秒）",
      abs(raw_added - expect_added) < 5_000_000,
      f"{raw_added} vs {expect_added}")

with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "Bookmarks"
    browsers.write_chromium(p, tree, "chrome")
    back = browsers.read_chromium(p, "chrome")
    check("写回再读：三条书签都在", back.count_sites() == 3,
          str(sorted(s.url for s in back.iter_sites())))
    site = next(s for s in back.iter_sites() if s.url == "https://a.example/")
    check("时间戳往返一致", abs(site.date_added - now) <= 2, f"{site.date_added} vs {now}")

# ---------------------------------------------------------------- P0-1 / P1-8
print("== P0-1 / P1-8 Firefox 写回保留历史与标签；读取保留空文件夹 ==")
with tempfile.TemporaryDirectory() as td:
    db = Path(td) / "places.sqlite"
    conn = sqlite3.connect(db)
    conn.executescript("""
    CREATE TABLE moz_places (id INTEGER PRIMARY KEY, url TEXT, title TEXT, rev_host TEXT,
        visit_count INTEGER, hidden INTEGER, typed INTEGER, frecency INTEGER,
        guid TEXT NOT NULL UNIQUE CHECK(length(guid)=12));
    CREATE TABLE moz_bookmarks (id INTEGER PRIMARY KEY, type INTEGER, parent INTEGER,
        position INTEGER, title TEXT, fk INTEGER, dateAdded INTEGER, lastModified INTEGER,
        guid TEXT NOT NULL UNIQUE CHECK(length(guid)=12));
    CREATE TABLE moz_historyvisits (id INTEGER PRIMARY KEY, place_id INTEGER,
        visit_date INTEGER);
    INSERT INTO moz_places (id, url, title, visit_count, guid) VALUES
        (1, 'https://old.example/', '旧书签', 1, 'placeold____'),
        (2, 'https://history.example/', '只访问过', 9, 'placehist___');
    INSERT INTO moz_historyvisits (place_id, visit_date) VALUES (2, 1700000000000000);
    INSERT INTO moz_bookmarks (id, type, parent, position, title, fk, dateAdded, lastModified, guid)
        VALUES (1, 2, 0, 0, '', NULL, 0, 0, 'root________'),
               (2, 2, 1, 0, '书签菜单', NULL, 0, 0, 'menu________'),
               (3, 2, 1, 1, '书签工具栏', NULL, 0, 0, 'toolbar_____'),
               (4, 2, 1, 2, '其他书签', NULL, 0, 0, 'unfiled_____'),
               (5, 2, 1, 3, '移动设备书签', NULL, 0, 0, 'mobile______'),
               (6, 2, 1, 4, 'tags', NULL, 0, 0, 'tags________'),
               (20, 1, 2, 0, '旧书签', 1, 0, 0, 'oldbookmark_'),
               (21, 2, 2, 1, '旧文件夹', NULL, 0, 0, 'oldfolder___'),
               (22, 1, 21, 0, '夹内书签', 1, 0, 0, 'oldnested___'),
               (30, 2, 6, 0, '标签A', NULL, 0, 0, 'tagfolder___'),
               (31, 1, 30, 0, '旧书签', 1, 0, 0, 'tagentry____');
    """)
    conn.commit()
    conn.close()

    read = browsers.read_firefox(db)
    parts = {c.partition for c in read.children}
    check("读取保留空的移动设备分区", "mobile" in parts, str(sorted(parts)))
    check("读取不再把 tags 当书签文件夹", all(c.name != "tags" for c in read.children),
          str([c.name for c in read.children]))

    new_tree = make_root("Firefox 书签")
    toolbar = Bookmark(name="书签工具栏", partition="toolbar")
    toolbar.children.append(Bookmark(name="新书签", url="https://new.example/"))
    new_tree.children.append(toolbar)

    browsers.write_firefox(db, new_tree)

    conn = sqlite3.connect(db)
    hist = conn.execute("SELECT COUNT(*) FROM moz_places WHERE id = 2").fetchone()[0]
    visits = conn.execute("SELECT COUNT(*) FROM moz_historyvisits").fetchone()[0]
    tags_root = conn.execute("SELECT COUNT(*) FROM moz_bookmarks WHERE id = 6").fetchone()[0]
    tag_rows = conn.execute("SELECT COUNT(*) FROM moz_bookmarks WHERE parent = 6").fetchone()[0]
    new_rows = conn.execute("SELECT COUNT(*) FROM moz_bookmarks WHERE parent = 3").fetchone()[0]
    rev = conn.execute(
        "SELECT rev_host FROM moz_places WHERE url = 'https://new.example/'").fetchone()
    ids_left = {row[0] for row in conn.execute("SELECT id FROM moz_bookmarks")}
    orphans = [row for row in conn.execute("SELECT id, parent FROM moz_bookmarks")
               if row[1] not in ids_left and row[1] != 0]
    conn.close()
    check("浏览历史（未被书签引用的 place）未被删除", hist == 1)
    check("历史访问记录未被清空", visits == 1)
    check("标签根 id=6 保留", tags_root == 1)
    check("标签记录保留", tag_rows == 1)
    check("新书签写入 toolbar 根", new_rows == 1, f"{new_rows} 行")
    check("rev_host 为反转主机名并补尾点", bool(rev) and rev[0] == "elpmaxe.wen.",
          rev[0] if rev else "")
    check("旧书签的整棵子树已删除（无孤儿行）", not orphans,
          f"{len(orphans)} 条孤儿；旧行 20/21/22 是否残留："
          f"{sorted(ids_left & {20, 21, 22})}")

# ---------------------------------------------------------------- P1-7 / P2-15
print("== P1-7 加密写回不再降级明文；P2-15 异或性能/正确性 ==")
with tempfile.TemporaryDirectory() as td:
    weird = Path(td) / "Bookmarks"
    weird.write_bytes(b"\x01\x02\x03\x04not-a-known-cipher" * 20)
    try:
        secure.save_bookmark_file(weird, {"roots": {}}, "qq")
        check("未知加密格式拒绝写回", False, "未抛异常")
    except NotImplementedError:
        check("未知加密格式拒绝写回", True)
        check("原文件未被改写", weird.read_bytes()[:4] == b"\x01\x02\x03\x04")

payload = bytes(i % 256 for i in range(1000))
naive = bytes(b ^ b"key"[i % 3] for i, b in enumerate(payload))
fast = secure.xor_bytes(payload, b"key")
check("xor_bytes 与逐字节实现一致", fast == naive, f"{fast[:4]!r}")

big = os.urandom(8 * 1024 * 1024)
t0 = time.perf_counter()
secure.xor_bytes(big, b"qqbrowser")
dt = time.perf_counter() - t0
check("8MB 异或耗时 < 0.2s", dt < 0.2, f"{dt * 1000:.0f} ms")

# ---------------------------------------------------------------- P2-10 / P2-11
print("== P2-10 favicon 不外泄；P2-11 打开 URL 的白名单 ==")
cands = favicon.favicon_candidates("https://www.example.com/page")
check("favicon 不再请求 google", all("google" not in c for c in cands), str(cands))
check("favicon 仍请求站点自身", any("example.com/favicon.ico" in c for c in cands), str(cands))
check("open_url 拒绝命令行开关", browsers.open_url("--disable-web-security") is False)
check("open_url 拒绝 javascript:", browsers.open_url("javascript:alert(1)") is False)

# ---------------------------------------------------------------- P0-2 追加导入
print("== P0-2 追加导入在目标未载入时先读取，而不是静默覆盖 ==")
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
import main as M  # noqa: E402

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    profile_dir = root / "Default"
    profile_dir.mkdir()
    target_file = profile_dir / "Bookmarks"

    def write_tree(path, names):
        t = make_root("书签栏")
        for n in names:
            t.children.append(Bookmark(name=n, url=f"https://{n}.example/"))
        browsers.write_chromium(path, t, "chrome")

    write_tree(target_file, ["t1", "t2"])
    spec = browsers.spec_of("chrome")
    prof = browsers.ProfileInfo(spec=spec, profile_dir=profile_dir, profile_name="Default",
                                bookmark_file=target_file, readable=True, sites=2, folders=1)

    src_file = root / "src" / "Bookmarks"
    src_file.parent.mkdir()
    write_tree(src_file, ["s1", "s2"])
    src_prof = browsers.ProfileInfo(spec=spec, profile_dir=src_file.parent,
                                    profile_name="Default", bookmark_file=src_file,
                                    readable=True, sites=2, folders=1)

    win = M.MainWindow(auto_scan=False)
    src = M.BrowserEntry(name="源", color="#000", source="chrome", kind="chromium",
                         profile=src_prof, sites=2, folders=1, tree=browsers.read_profile(src_prof))
    dst = M.BrowserEntry(name="目标", color="#000", source="chrome", kind="chromium",
                         profile=prof, sites=2, folders=1, tree=None)   # 关键：未载入
    win.entries = [src, dst]
    win._rebuild_browser_list()
    win._refresh_combos()
    win.src_combo.setCurrentIndex(0)
    win.dst_combo.setCurrentIndex(1)
    win.rb_append.setChecked(True)
    M.DLG.ConfirmDialog.exec = lambda self: QDialog.DialogCode.Accepted
    win.import_to_target()
    # 追加导入已改为后台读取目标：等载入回调完成合并后再断言。
    deadline = time.time() + 10
    while time.time() < deadline:
        app.processEvents()
        if dst.tree is not None and dst.tree.count_sites() == 4:
            break
        time.sleep(0.02)
    merged = browsers.read_profile(prof)
    names = sorted(s.name for s in merged.iter_sites())
    check("追加导入结果为 4 条（未丢失目标原有书签）", merged.count_sites() == 4, str(names))
    check("目标原有书签仍在", names == ["s1", "s2", "t1", "t2"], str(names))
    win.close()

# ---------------------------------------------------------------- P2-12 清空
print("== P2-12 清空后计数/下拉同步 ==")
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    profile_dir = root / "Default"
    profile_dir.mkdir()
    target_file = profile_dir / "Bookmarks"
    t = make_root("书签栏")
    t.children.append(Bookmark(name="x", url="https://x.example/"))
    browsers.write_chromium(target_file, t, "chrome")
    spec = browsers.spec_of("chrome")
    prof = browsers.ProfileInfo(spec=spec, profile_dir=profile_dir, profile_name="Default",
                                bookmark_file=target_file, readable=True, sites=1, folders=1)
    win = M.MainWindow(auto_scan=False)
    dst = M.BrowserEntry(name="目标", color="#000", source="chrome", kind="chromium",
                         profile=prof, sites=1, folders=1, tree=browsers.read_profile(prof))
    win.entries = [dst]
    win._rebuild_browser_list()
    win._refresh_combos()
    win.browser_list.setCurrentRow(0)
    win.dst_combo.setCurrentIndex(0)
    win.clear_target()
    check("清空后 dst.sites == 0", dst.sites == 0, str(dst.sites))
    check("清空后 dst.tree 为空树", dst.tree is not None and dst.tree.count_sites() == 0)
    check("清空后下拉框标签同步", "0 条" in win.dst_combo.currentText()
          or win.dst_combo.currentText().endswith("（0 条）"), win.dst_combo.currentText())
    win.close()

# ---------------------------------------------------------------- P2-13 / P2-16 / 保留策略
print("== P2-13 备份类型校验；P2-16 WAL 附属文件；备份保留策略 ==")
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    sqlite_like = root / "places.sqlite"
    sqlite_like.write_bytes(b"SQLite format 3\x00" + b"\x00" * 20)
    json_like = root / "Bookmarks"
    json_like.write_bytes(b'{"roots":{}}')
    check("Firefox 目标接受 SQLite 备份", M._backup_kind_matches("firefox", sqlite_like))
    check("Firefox 目标拒绝 JSON 备份", not M._backup_kind_matches("firefox", json_like))
    check("Chromium 目标接受 JSON 备份", M._backup_kind_matches("chromium", json_like))
    check("Chromium 目标拒绝 SQLite 备份", not M._backup_kind_matches("chromium", sqlite_like))

    main_file = root / "places.sqlite"
    Path(str(main_file) + "-wal").write_bytes(b"wal-data")
    Path(str(main_file) + "-shm").write_bytes(b"shm-data")
    backups = root / "backups"
    made = browsers.backup_file(main_file, backups)
    check("备份同时复制 -wal", Path(str(made) + "-wal").exists())
    check("备份同时复制 -shm", Path(str(made) + "-shm").exists())

    prune_dir = root / "prune"
    prune_dir.mkdir()
    for i in range(205):
        p = prune_dir / f"x_{i:03d}.bak"
        p.write_bytes(b"x")
        os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
    win_prune = M.MainWindow(auto_scan=False)
    win_prune.backup_dir = prune_dir
    win_prune._prune_backups(keep=200)
    left = len(list(prune_dir.glob("*.bak")))
    check("超过 200 份时删除最旧的备份", left == 200, f"{left} 份")
    win_prune.close()

# ---------------------------------------------------------------- P1-6 / P2-11 编辑防护
print("== P1-6 禁止把文件夹移入自身子孙；P2-11 非法 URL 拒绝保存 ==")
warnings: list[str] = []
M.QMessageBox.warning = staticmethod(lambda parent, title, text, *a, **k: warnings.append(text))
win = M.MainWindow(auto_scan=False)
entry = M.BrowserEntry(name="合成", color="#000", source="chrome", kind="chromium",
                       readable=True, sites=1, folders=2)
root_node = make_root("书签栏")
folder_a = Bookmark(name="A")
folder_b = Bookmark(name="B")
folder_a.children.append(folder_b)
root_node.children.append(folder_a)
entry.tree = root_node
win.entries = [entry]
win.current = entry
win._rebuild_browser_list()
win.ed_name.setText("A")
win._selected_nodes = lambda: [(None, folder_a)]
win._target_folder = lambda _text: folder_b
win.save_detail()
check("移入自身子孙被拒绝", bool(warnings) and "子文件夹" in warnings[-1],
      warnings[-1] if warnings else "")
check("被拒绝后树结构未变", folder_a is root_node.children[0]
      and folder_b is folder_a.children[0])

site = Bookmark(name="站点", url="https://ok.example/")
root_node.children.append(site)
win.ed_name.setText("站点")
win.ed_url.setText("--disable-web-security")
win.ed_folder.clear()
win.ed_folder.addItem("（根目录 / 书签栏）")
win._selected_nodes = lambda: [(None, site)]
warnings.clear()
win.save_detail()
check("非法网址被拒绝保存", site.url == "https://ok.example/",
      site.url)
win.close()

# ---------------------------------------------------------------- P3 懒加载 favicon
print("== P3 favicon 懒加载队列 ==")
from ui import favicon_loader as FL  # noqa: E402

FL.fetch_favicon_bytes = lambda url, timeout=0: b""
loader = FL.FaviconLoader(batch_size=3, interval_ms=0)
ready: list[int] = []
loader.icon_ready.connect(lambda key, data: ready.append(key))
loader.reset([])
loader.enqueue([(1, "https://a/"), (2, "https://b/"), (3, "https://c/")])
deadline = time.time() + 3
while time.time() < deadline and len(ready) < 3:
    app.processEvents()
    time.sleep(0.01)
check("enqueue 追加的任务会被执行", sorted(ready) == [1, 2, 3], str(sorted(ready)))

# ---------------------------------------------------------------- P3 导入异步
print("== P3 HTML 导入在后台解析 ==")
with tempfile.TemporaryDirectory() as td:
    html_path = Path(td) / "bookmarks.html"
    html_path.write_text(
        "<!DOCTYPE NETSCAPE-Bookmark-file-1><html><body><dl><p>"
        '<DT><A HREF="https://async.example/">异步书签</A>'
        "</DL></body></html>", encoding="utf-8")

    class FakeSel:
        def __init__(self, tree, parent=None):
            self._tree = tree

        def exec(self):
            return QDialog.DialogCode.Accepted

        def chosen_tree(self):
            return self._tree

    M.DLG.HtmlSelectDialog = FakeSel
    M.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(html_path), ""))
    win = M.MainWindow(auto_scan=False)
    win.import_html()
    deadline = time.time() + 10
    while time.time() < deadline and not any(e.is_file_source for e in win.entries):
        app.processEvents()
        time.sleep(0.02)
    added = [e for e in win.entries if e.is_file_source]
    check("后台解析完成后加入书签源", len(added) == 1 and added[0].sites == 1,
          f"{len(added)} 个源")
    win.close()

# ---------------------------------------------------------------- P2-14 重扫提示
print("== P2-14 有未写回修改时，重新扫描先确认 ==")
win = M.MainWindow(auto_scan=False)
entry = M.BrowserEntry(name="合成", color="#000", source="chrome", kind="chromium",
                       readable=True, sites=0, folders=0)
entry.tree = make_root("书签栏")
win.entries = [entry]
win.current = entry
win._refresh_entry_counts(entry)
check("编辑后 dirty 置位", entry.dirty is True)
asked: list[str] = []
M.QMessageBox.question = staticmethod(
    lambda *a, **k: (asked.append("q"), M.QMessageBox.StandardButton.No)[1])
win.start_scan()
check("确认框被弹出", bool(asked))
check("选择“否”后不启动扫描", win._scan_running is False)
win.close()

# ---------------------------------------------------------------- 本轮复核 13 项
print("== 本轮复核：13 项修复回归 ==")
guid = browsers._new_guid()
check("Firefox GUID 为 12 字符", len(guid) == 12, guid)
check("Firefox rev_host 使用主机名倒序",
      browsers._firefox_rev_host("https://www.example.com/a") == "moc.elpmaxe.www.",
      browsers._firefox_rev_host("https://www.example.com/a"))

with tempfile.TemporaryDirectory() as td:
    bom_file = Path(td) / "Bookmarks"
    bom_file.write_bytes(b"\xef\xbb\xbf" + json.dumps({
        "roots": {"bookmark_bar": {"children": [
            {"type": "url", "name": "BOM", "url": "https://bom.example/"}]},
                  "other": {"children": []}, "synced": {"children": []}},
        "version": 1}, ensure_ascii=False).encode("utf-8"))
    check("带 BOM 的 Chromium 文件可读", browsers.read_chromium(bom_file).count_sites() == 1)

    utf16_html = Path(td) / "utf16.html"
    utf16_html.write_text(
        "<!DOCTYPE NETSCAPE-Bookmark-file-1><dl><p>"
        '<DT><A HREF="https://utf16.example/">UTF16</A></DL>', encoding="utf-16")
    check("UTF-16 编码的 HTML 可导入",
          html_io.import_html(utf16_html)[1] == 1)

check("书签网址白名单接受合法 https", validate.valid_bookmark_url("https://example.com/"))
check("书签网址白名单拒绝空值",
      not validate.valid_bookmark_url("  ") and not validate.valid_bookmark_url(""))
check("书签网址白名单拒绝 javascript:",
      not validate.valid_bookmark_url("javascript:alert(1)"))
check("书签网址白名单拒绝伪协议字符串",
      not validate.valid_bookmark_url("httpnotaurllike"))

# 原子导出：模拟替换失败时，旧文件必须保持原样
with tempfile.TemporaryDirectory() as td:
    target = Path(td) / "old.html"
    target.write_text("SENTINEL", encoding="utf-8")
    saved_replace = html_io.os.replace
    html_io.os.replace = lambda *_a, **_k: (_ for _ in ()).throw(OSError("模拟替换失败"))
    try:
        html_io.export_html(make_root("书签栏"), target)
    except OSError:
        pass
    finally:
        html_io.os.replace = saved_replace
    check("导出失败时旧文件未被截断", target.read_text(encoding="utf-8") == "SENTINEL")

# 加密 codec 记忆上限
saved_memo = dict(secure._CODEC_MEMO)
try:
    secure._CODEC_MEMO.clear()
    for i in range(secure.MAX_CODEC_MEMO + 20):
        secure._remember_codec(f"key-{i}", secure.PlainCodec())
    check("codec 记忆按上限裁剪", len(secure._CODEC_MEMO) == secure.MAX_CODEC_MEMO,
          str(len(secure._CODEC_MEMO)))
finally:
    secure._CODEC_MEMO.clear()
    secure._CODEC_MEMO.update(saved_memo)

# 取消校验：不再提交后续任务
saved_check_url = validate.check_url
calls: list[str] = []
validate.check_url = lambda u: (calls.append(u), validate.CheckResult(u, "ok"))[1]
try:
    started = time.time()
    validate.check_many([f"https://cancel{i}.example/" for i in range(50)],
                        workers=4, should_stop=lambda: True)
    check("取消校验及时停止提交", len(calls) <= 4 and time.time() - started < 2,
          f"{len(calls)} 次请求")
finally:
    validate.check_url = saved_check_url

# 稳定键：重扫重建对象后仍可恢复源/目标选择
import types  # noqa: E402
dummy_profile = types.SimpleNamespace(profile_dir=Path("C:/Fake/Default"),
                                      profile_name="Default",
                                      bookmark_file=Path("C:/Fake/Default/Bookmarks"))
entry_old = M.BrowserEntry(name="测试", color="#000", source="chrome", kind="chromium",
                           profile=dummy_profile)
entry_new = M.BrowserEntry(name="测试", color="#000", source="chrome", kind="chromium",
                           profile=dummy_profile)
check("同一 Profile 的 key 跨对象稳定", entry_old.key == entry_new.key)
check("不同 Source 的 key 可区分",
      entry_old.key != M.BrowserEntry(name="测试", color="#000", source="edge",
                                      kind="chromium", profile=dummy_profile).key)

win = M.MainWindow(auto_scan=False)
check("校验锁禁用菜单入口", "scan" in win._menu_actions)
win._set_browser_lock(True)
check("校验期间 F5 菜单项被禁用", not win._menu_actions["scan"].isEnabled())
win._set_browser_lock(False)
check("校验结束后 F5 菜单项恢复", win._menu_actions["scan"].isEnabled())

a = M.BrowserEntry(name="A", color="#000", source="chrome", kind="chromium")
b = M.BrowserEntry(name="B", color="#000", source="edge", kind="chromium")
tree_a = make_root("A 的书签")
tree_b = make_root("B 的书签")
a.tree, b.tree = tree_a, tree_b
win.entries = [a, b]
win.current = b
win._load_seq = 1
win._load_entries[1] = a
win._on_load_done(1, tree_a, "")
check("在途读取结果写回目标而不是当前源", a.tree is tree_a and b.tree is tree_b)

win._on_scan_done([])
check("空扫描清空当前源与书签树",
      win.current is None and win.tree.topLevelItemCount() == 0)
check("空扫描清空源/目标下拉框",
      win.src_combo.count() == 0 and win.dst_combo.count() == 0)
check("空扫描把书签统计清零", win._stat_values[1][0].text() == "0",
      win._stat_values[1][0].text())

html_entry = M.BrowserEntry(name="HTML", color="#000", source="html", kind="html",
                            html_path=Path("C:/Fake/bookmarks.html"), sites=1,
                            tree=make_root("导入的书签"))
html_entry.tree.children.append(Bookmark(name="站点", url="https://html.example/"))
win.entries = [html_entry]
win.current = html_entry
win._refresh_stats()
win._remove_html_entry(html_entry)
check("移除 HTML 后统计同步清零", win._stat_values[1][0].text() == "0",
      win._stat_values[1][0].text())

left = M.BrowserEntry(name="左", color="#000", source="chrome", kind="chromium",
                      profile=types.SimpleNamespace(bookmark_file=Path("C:/Fake/Default/Bookmarks")))
right = M.BrowserEntry(name="右", color="#000", source="chrome", kind="chromium",
                       profile=types.SimpleNamespace(bookmark_file=Path("C:/Fake/Default/Bookmarks")))
check("不同对象但同一文件时判定同源", win._same_source(left, right))

dlg = M.DLG.AddBookmarkDialog(None)
dlg.name_edit.setText("空网址书签")
dlg._accept_if_valid()
check("添加书签拒绝空网址", dlg.result() != QDialog.DialogCode.Accepted)
dlg.close()

win.close()

print(f"\n结果：PASS {ok} / FAIL {bad}")
sys.exit(0 if bad == 0 else 1)
