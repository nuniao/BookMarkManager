# -*- coding: utf-8 -*-
"""对话框：手动添加浏览器、HTML 导入选择、确认导入/清空。"""
from __future__ import annotations

import platform
import sys
from pathlib import Path

from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR, Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from core import browsers, paths, validate
from core.model import Bookmark, fmt_time, make_root

from . import theme as TH


class HtmlSelectDialog(QDialog):
    """HTML 导入选择：勾选需要导入的书签 / 文件夹。"""

    def __init__(self, tree: Bookmark, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("选择要导入的书签")
        self.resize(680, 560)
        self.tree_data = tree
        self._items: dict[int, Bookmark] = {}   # id(QTreeWidgetItem) -> Bookmark

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        head = QLabel(f'共 {tree.count_sites()} 条书签、{tree.count_folders()} 个文件夹；'
                      f'勾选要导入的条目后点击“导入选中项”。')
        head.setObjectName("CardHint")
        lay.addWidget(head)

        row = QHBoxLayout()
        row.setSpacing(8)
        for text, slot in (("全选", lambda: self._set_all(True)),
                           ("全不选", lambda: self._set_all(False)),
                           ("仅选书签", self._check_sites_only),
                           ("展开全部", lambda: self.tree.expandAll()),
                           ("折叠全部", lambda: self.tree.collapseAll())):
            b = QPushButton(text)
            b.setObjectName("Mini")
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        self.count_label = QLabel()
        self.count_label.setObjectName("CardHint")
        row.addWidget(self.count_label)
        lay.addLayout(row)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["名称", "网址", "添加时间"])
        self.tree.setUniformRowHeights(True)
        # 高亮仅用于人工查看，导入结果完全以勾选框为准
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setColumnWidth(0, 300)
        self.tree.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.tree, 1)
        self._fill(tree)

        buttons = QDialogButtonBox()
        ok = buttons.addButton("导入选中项", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("Primary")
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    # ------------------------------------------------------------------
    def _fill(self, tree: Bookmark) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()

        def add(parent_item, node: Bookmark) -> None:
            if node.is_folder:
                item = QTreeWidgetItem([node.name, "", ""])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked)
                if parent_item is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent_item.addChild(item)
                self._items[id(item)] = node
                for child in node.children:
                    add(item, child)
            else:
                item = QTreeWidgetItem([node.name, node.url, fmt_time(node.date_added)])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked)
                item.setToolTip(1, node.url)
                if parent_item is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent_item.addChild(item)
                self._items[id(item)] = node

        for child in tree.children:
            add(None, child)
        self.tree.expandAll()
        self.tree.blockSignals(False)
        self._update_count()

    def _set_all(self, checked: bool) -> None:
        self.tree.blockSignals(True)
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for item in _all_items(self.tree):
            item.setCheckState(0, state)
        self.tree.blockSignals(False)
        self._update_count()

    def _check_sites_only(self) -> None:
        self.tree.blockSignals(True)
        for item in _all_items(self.tree):
            node = self._items.get(id(item))
            if node is None:
                continue
            item.setCheckState(0, Qt.CheckState.Checked if not node.is_folder
                               else Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._update_count()

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if column != 0:
            return
        state = item.checkState(0)
        node = self._items.get(id(item))
        self.tree.blockSignals(True)
        try:
            # 勾选/取消勾选文件夹时级联到所有后代（半选态不向下级联）
            if node is not None and node.is_folder and state != Qt.CheckState.PartiallyChecked:
                for child in self._child_items(item):
                    child.setCheckState(0, state)
            # 子项变化后，向上刷新父文件夹的勾选态（全选/未选/半选）
            self._sync_parent_states(item.parent())
        finally:
            self.tree.blockSignals(False)
        self._update_count()

    def _sync_parent_states(self, parent: QTreeWidgetItem | None) -> None:
        """根据子项状态自下而上刷新父文件夹：全选=Checked，全不选=Unchecked，否则半选。"""
        while parent is not None:
            count = parent.childCount()
            states = [parent.child(i).checkState(0) for i in range(count)]
            all_checked = count > 0 and all(s == Qt.CheckState.Checked for s in states)
            any_checked = any(s != Qt.CheckState.Unchecked for s in states)
            if all_checked:
                new_state = Qt.CheckState.Checked
            elif not any_checked:
                new_state = Qt.CheckState.Unchecked
            else:
                new_state = Qt.CheckState.PartiallyChecked
            if parent.checkState(0) != new_state:
                parent.setCheckState(0, new_state)
            parent = parent.parent()

    def _child_items(self, item: QTreeWidgetItem):
        for i in range(item.childCount()):
            child = item.child(i)
            yield child
            yield from self._child_items(child)

    def _update_count(self) -> None:
        sites, folders = self.selection()
        self.count_label.setText(f"已勾选 {len(sites)} 条书签 · {len(folders)} 个文件夹")

    # ------------------------------------------------------------------
    def selection(self) -> tuple[set[int], set[int]]:
        """返回 (勾选的书签 id 集合, 整棵子树全选的文件夹 id 集合)。

        以每个书签节点**自身的勾选状态**为准；文件夹只有在整棵子树都被勾选时
        才作为“整文件夹”加入结果（供 filter_tree 整体保留），否则只收集被勾选
        的叶子节点。这样父文件夹仍处于勾选态时，用户单独取消的子项不会被带回。

        身份使用 ``id(node)`` 而非 URL：同一个网址在文件里出现两次时，
        取消其中一条不会因为另一条仍被勾选而“复活”。
        """
        sites: set[int] = set()
        folders: set[int] = set()

        def subtree_all_checked(item: QTreeWidgetItem) -> bool:
            node = self._items.get(id(item))
            if node is None:
                return False
            if not node.is_folder:
                return item.checkState(0) == Qt.CheckState.Checked
            if item.childCount() == 0:            # 空文件夹：自身勾选即视为全选
                return item.checkState(0) == Qt.CheckState.Checked
            return all(subtree_all_checked(item.child(i)) for i in range(item.childCount()))

        def walk(item: QTreeWidgetItem) -> None:
            node = self._items.get(id(item))
            if node is None:
                return
            checked = item.checkState(0) == Qt.CheckState.Checked
            if node.is_folder:
                if checked and subtree_all_checked(item):
                    folders.add(id(node))         # 仅整文件夹全选时才整体保留
                for i in range(item.childCount()):
                    walk(item.child(i))
            elif checked:
                sites.add(id(node))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return sites, folders

    def chosen_tree(self) -> Bookmark:
        """按勾选结果裁剪出的书签树（严格以勾选框为准，忽略高亮行）。"""
        from core.html_io import filter_tree

        sites, folders = self.selection()
        return filter_tree(self.tree_data, keep_site_ids=sites, keep_folder_ids=folders)


class MoveToFolderDialog(QDialog):
    """批量移动：用树形列表框逐级选择目标文件夹。"""

    def __init__(self, root: Bookmark, moving: list[Bookmark], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("移动到文件夹")
        self.resize(560, 460)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        sites = sum(n.count_sites() for n in moving)
        folders = sum(n.count_folders() for n in moving)
        tip = QLabel(f"将把选中的 {len(moving)} 个条目"
                     f"（{sites} 条书签、{folders} 个文件夹）移动到：")
        tip.setObjectName("CardHint")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        self.target_label = QLabel("目标：根目录 / 书签栏")
        self.target_label.setObjectName("CardHint")
        self.target_label.setWordWrap(True)
        lay.addWidget(self.target_label)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.tree.setMinimumHeight(280)
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        lay.addWidget(self.tree, 1)

        def contains(ancestor: Bookmark, node: Bookmark) -> bool:
            if ancestor is node:
                return True
            return any(contains(c, node) for c in ancestor.children)

        moving_folders = [n for n in moving if n.is_folder]

        def add_children(parent_item: QTreeWidgetItem, node: Bookmark) -> None:
            for child in node.children:
                if not child.is_folder:
                    continue
                # 不能移动到“正在移动的文件夹”本身或其子孙里（会形成环）
                if any(contains(m, child) for m in moving_folders):
                    continue
                item = QTreeWidgetItem([child.name])
                item.setData(0, Qt.ItemDataRole.UserRole, child)
                parent_item.addChild(item)
                add_children(item, child)

        root_item = QTreeWidgetItem(["（根目录 / 书签栏）"])
        root_item.setData(0, Qt.ItemDataRole.UserRole, None)
        self.tree.addTopLevelItem(root_item)
        add_children(root_item, root)
        self.tree.setCurrentItem(root_item)
        root_item.setExpanded(True)

        buttons = QDialogButtonBox()
        ok = buttons.addButton("移动", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("Primary")
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _path(self, item: QTreeWidgetItem | None) -> str:
        names = []
        cur = item
        while cur is not None:
            text = cur.text(0)
            if text != "（根目录 / 书签栏）":
                names.append(text)
            cur = cur.parent()
        return " / ".join(reversed(names)) or "根目录 / 书签栏"

    def _on_selection_changed(self) -> None:
        item = self.tree.currentItem()
        if item is not None and item.childCount():
            item.setExpanded(True)        # 选中文件夹后展开，直接看到下一级
        self.target_label.setText(f"目标：{self._path(item)}")

    def target(self) -> Bookmark | None:
        """返回目标文件夹；None 表示根目录 / 书签栏。"""
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None


class AddBookmarkDialog(QDialog):
    """新增 / 编辑书签：名称 + 网址。"""

    def __init__(self, parent=None, name: str = "", url: str = "",
                 title: str = "添加书签") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(520, 190)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("例如：Python 官方文档")
        self.url_edit = QLineEdit(url)
        self.url_edit.setPlaceholderText("https://…")
        grid.addWidget(QLabel("名称"), 0, 0)
        grid.addWidget(self.name_edit, 0, 1)
        grid.addWidget(QLabel("网址"), 1, 0)
        grid.addWidget(self.url_edit, 1, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        tip = QLabel("保存后只修改内存中的书签树，点“写入浏览器”时才会写回文件（并自动备份）。")
        tip.setObjectName("CardHint")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        lay.addStretch(1)

        buttons = QDialogButtonBox()
        ok = buttons.addButton("确定", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("Primary")
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        ok.clicked.connect(self._accept_if_valid)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _accept_if_valid(self) -> None:
        if not self.name_edit.text().strip():
            self.name_edit.setPlaceholderText("名称不能为空")
            self.name_edit.setFocus()
            return
        url = self.url_edit.text().strip()
        if not url:
            self.url_edit.setPlaceholderText("网址不能为空")
            self.url_edit.setFocus()
            return
        if not validate.valid_bookmark_url(url):
            self.url_edit.setPlaceholderText("网址无效或协议不被支持")
            self.url_edit.setFocus()
            return
        self.accept()

    def bookmark_name(self) -> str:
        return self.name_edit.text().strip()

    def bookmark_url(self) -> str:
        return self.url_edit.text().strip()


class AddBrowserDialog(QDialog):
    """手动添加：选择浏览器或直接指定书签文件 / 目录。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("导入浏览器")
        self.resize(620, 260)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        tip = QLabel("适用于便携版、绿色版或安装在非常规目录的浏览器：\n"
                     "选择浏览器类型，再指定它的书签文件（Bookmarks / places.sqlite）或所在目录。")
        tip.setObjectName("CardHint")
        tip.setWordWrap(True)
        lay.addWidget(tip)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("浏览器类型"))
        self.combo = QComboBox()
        for spec in browsers.SPECS:
            enc = "（可能加密）" if spec.encrypted else ""
            self.combo.addItem(f"{spec.name}{enc}", spec.key)
        self.combo.addItem("其他 / Chromium 内核（通用）", "__generic__")
        self.combo.setCurrentIndex(0)
        row1.addWidget(self.combo, 1)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(r"例如 D:\Program Files\Chrome\...\Default\Bookmarks")
        b_file = QPushButton("选择文件…")
        b_file.clicked.connect(self._pick_file)
        b_dir = QPushButton("选择目录…")
        b_dir.clicked.connect(self._pick_dir)
        row2.addWidget(self.path_edit, 1)
        row2.addWidget(b_file)
        row2.addWidget(b_dir)
        lay.addLayout(row2)

        self.status = QLabel(" ")
        self.status.setObjectName("CardHint")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        lay.addStretch(1)

        buttons = QDialogButtonBox()
        ok = buttons.addButton("添加并读取", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setObjectName("Primary")
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        ok.clicked.connect(self._validate)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择书签文件", "",
            "书签文件 (Bookmarks Bookmarks.bak places.sqlite *.json *.html);;所有文件 (*)")
        if path:
            self.path_edit.setText(path)

    def _pick_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择浏览器数据目录或 Profile 目录")
        if path:
            self.path_edit.setText(path)

    def _validate(self) -> None:
        path = Path(self.path_edit.text().strip().strip('"'))
        if not path.exists():
            self.status.setText("⚠ 路径不存在，请检查")
            return
        try:
            hit = browsers.probe_path(path, self.combo.currentData())
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"⚠ 读取失败：{exc}")
            return
        if hit is None:
            self.status.setText("⚠ 这里没找到书签文件，请选择 Bookmarks / places.sqlite 或它所在目录")
            return
        self.hit = hit
        total = sum(p.sites for p in hit.profiles)
        self.status.setText(f"✓ 已找到 {len(hit.profiles)} 个配置，共 {total} 条书签")
        self.accept()


class AboutDialog(QDialog):
    """关于：品牌信息、简介、支持浏览器、运行环境、目录位置与版权。"""

    def __init__(self, version: str, parent=None, data_dir: str = "",
                 base_dir: str = "", backup_dir: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("关于书签管理器")
        self.setObjectName("Root")
        self.setFixedWidth(560)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)

        c = TH.tokens()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 18)
        lay.setSpacing(12)

        # 顶部：图标 + 名称 / 版本 / 副标题
        head = QHBoxLayout()
        head.setSpacing(16)
        logo = QLabel()
        logo.setFixedSize(64, 64)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_path = paths.resource_dir() / "assets" / "icon_128.png"
        if not icon_path.exists():
            icon_path = paths.app_dir() / "assets" / "icon_128.png"
        if icon_path.exists():
            logo.setPixmap(QPixmap(str(icon_path)).scaled(
                64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        else:
            logo.setText("签")
            logo.setStyleSheet(
                f"background: {c.ACCENT}; color: #ffffff; font-size: 26px;"
                f" font-weight: 700; border-radius: 14px;")
        head.addWidget(logo)

        col = QVBoxLayout()
        col.setSpacing(2)
        name = QLabel("书签管理器")
        name.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {c.TEXT};")
        col.addWidget(name)
        ver = QLabel(f"v{version}")
        ver.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {c.ACCENT};")
        col.addWidget(ver)
        sub = QLabel("跨浏览器书签导入 / 导出 · 编辑 · 校验")
        sub.setStyleSheet(f"font-size: 12px; color: {c.TEXT_MUTED};")
        col.addWidget(sub)
        col.addStretch(1)
        head.addLayout(col, 1)
        lay.addLayout(head)

        lay.addWidget(self._divider(c))

        # 简介
        lay.addWidget(self._section("简介", c))
        intro = QLabel()
        intro.setTextFormat(Qt.TextFormat.RichText)
        intro.setWordWrap(True)
        intro.setText(
            f'<div style="font-size:13px; color:{c.TEXT_SUB}; line-height:165%;">'
            "书签管理器是一款本地优先的跨浏览器书签工具，支持多款 Chromium / "
            "Firefox 内核浏览器的书签读取、导入、导出与有效性校验。"
            "所有数据仅在本机处理，写入浏览器前自动备份。</div>")
        lay.addWidget(intro)

        # 支持的浏览器（从 SPECS 动态生成，避免手写遗漏）
        lay.addWidget(self._section("支持的浏览器", c))
        browser_names = "、".join(spec.name for spec in browsers.SPECS)
        browser_label = QLabel(f"共 {len(browsers.SPECS)} 款：{browser_names}")
        browser_label.setWordWrap(True)
        browser_label.setStyleSheet(
            f"font-size: 11px; color: {c.TEXT_SUB}; background: {c.SURFACE_ALT};"
            f" border: 1px solid {c.BORDER}; border-radius: 8px;"
            f" padding: 8px 10px;")
        lay.addWidget(browser_label)

        # 加密浏览器说明
        encrypted_names = "、".join(s.name for s in browsers.SPECS if s.encrypted)
        if encrypted_names:
            enc_note = QLabel(
                f"加密浏览器说明：{encrypted_names} 的书签可能以私有格式加密。"
                "软件会自动尝试解密；若提示无法解密（如搜狗 QBCI01、360 360sefav），"
                "请先用该浏览器自带的“导出收藏夹”导出 HTML，"
                "再用本软件的“导入 HTML”加入；"
                "也可通过“工具 → 加密书签诊断”查看具体原因。")
            enc_note.setWordWrap(True)
            enc_note.setStyleSheet(
                f"font-size: 11px; color: {c.WARN_TEXT}; background: {c.WARN_SOFT};"
                f" border: 1px solid {c.WARN_BORDER}; border-radius: 8px;"
                f" padding: 8px 10px;")
            lay.addWidget(enc_note)

        # 功能要点（两列）
        lay.addWidget(self._section("主要功能", c))
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(5)
        for i, text in enumerate((
            "多浏览器自动识别与读取",
            "HTML 选择性导入 / 导出",
            "书签编辑 · 批量移动",
            "链接校验 · 自动备份恢复",
        )):
            item = QLabel(f"•  {text}")
            item.setStyleSheet(f"font-size: 12px; color: {c.TEXT_SUB};")
            grid.addWidget(item, i // 2, i % 2)
        lay.addLayout(grid)

        tag = QLabel("本地运行 · 数据不上传 · 写入前自动备份")
        tag.setStyleSheet(
            f"font-size: 11px; color: {c.ACCENT}; background: {c.ACCENT_SOFT};"
            f" border: 1px solid {c.ACCENT_BORDER}; border-radius: 9px;"
            f" padding: 4px 10px;")
        lay.addWidget(tag, 0, Qt.AlignmentFlag.AlignLeft)

        # 运行环境
        lay.addWidget(self._section("运行环境", c))
        runtime = QLabel(
            f"Python {sys.version_info.major}.{sys.version_info.minor}."
            f"{sys.version_info.micro} · Qt {QT_VERSION_STR}"
            f" · PyQt6 {PYQT_VERSION_STR}\n"
            f"操作系统：{platform.system()} {platform.release()} "
            f"({platform.machine()})")
        runtime.setWordWrap(True)
        runtime.setStyleSheet(f"font-size: 11px; color: {c.TEXT_SUB};")
        lay.addWidget(runtime)

        # 目录位置
        lay.addWidget(self._section("目录位置", c))
        path_grid = QGridLayout()
        path_grid.setHorizontalSpacing(10)
        path_grid.setVerticalSpacing(4)
        row = 0
        for label, value in (("程序目录", base_dir), ("数据目录", data_dir),
                             ("备份目录", backup_dir)):
            if not value:
                continue
            lab = QLabel(label)
            lab.setFixedWidth(60)
            lab.setStyleSheet(f"font-size: 11px; color: {c.TEXT_MUTED};")
            val = QLabel(value)
            val.setWordWrap(True)
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            val.setToolTip(value)
            val.setStyleSheet(f"font-size: 10px; color: {c.TEXT_SUB};")
            path_grid.addWidget(lab, row, 0, Qt.AlignmentFlag.AlignTop)
            path_grid.addWidget(val, row, 1)
            row += 1
        path_grid.setColumnStretch(1, 1)
        lay.addLayout(path_grid)

        lay.addWidget(self._divider(c))

        copyright_label = QLabel(
            "Copyright ©2003-2026 DBFF Studio, All Rights Reserved.")
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        copyright_label.setStyleSheet(f"font-size: 11px; color: {c.TEXT_MUTED};")
        lay.addWidget(copyright_label)

        buttons = QDialogButtonBox()
        close_btn = buttons.addButton("关闭", QDialogButtonBox.ButtonRole.AcceptRole)
        close_btn.setObjectName("Primary")
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)

        self.adjustSize()
        if parent is not None:
            geo = self.frameGeometry()
            geo.moveCenter(parent.frameGeometry().center())
            self.move(geo.topLeft())

    @staticmethod
    def _section(text: str, c) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {c.TEXT};")
        return label

    @staticmethod
    def _divider(c) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {c.BORDER};")
        return line


class ConfirmDialog(QDialog):
    """危险操作二次确认：必须输入指定文字才可继续。"""

    def __init__(self, title: str, lines: list[str], keyword: str, danger: bool = True,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        # 差异预览可能有多行内容，给确认框更高空间并允许后续滚动扩展。
        self.resize(620, 460)
        self.keyword = keyword

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        for i, text in enumerate(lines):
            lab = QLabel(text)
            lab.setWordWrap(True)
            if i == 0:
                lab.setStyleSheet("font-weight: 600; font-size: 14px;")
            lay.addWidget(lab)
        lay.addWidget(_divider())

        prompt = QLabel(f'如确认继续，请在下方输入 <b>{keyword}</b>：')
        prompt.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(prompt)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(keyword)
        self.edit.textChanged.connect(self._check)
        lay.addWidget(self.edit)
        lay.addStretch(1)

        self.buttons = QDialogButtonBox()
        self.ok = self.buttons.addButton("确认执行", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok.setObjectName("Danger" if danger else "Primary")
        self.ok.setEnabled(False)
        self.buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

    def _check(self, text: str) -> None:
        self.ok.setEnabled(text.strip() == self.keyword)


class ExportGuideDialog(QDialog):
    """私有加密内核的导出引导：列出可能已导出的 HTML，并可直接导入。"""

    def __init__(self, browser_name: str, candidates: list[Path], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("加密浏览器导出引导")
        self.resize(680, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        self.instructions = QLabel(
            f"{browser_name} 的书签使用了私有加密格式，本软件只能识别、不能解密。\n"
            "请在该浏览器中打开“收藏夹 / 书签管理器 → 导出收藏夹”，"
            "把 HTML 文件保存到“文档 / 桌面 / 下载”目录，然后点击“导入所选”。")
        self.instructions.setObjectName("CardHint")
        self.instructions.setWordWrap(True)
        lay.addWidget(self.instructions)

        self.candidate_list = QListWidget()
        self.set_candidates(candidates)
        lay.addWidget(self.candidate_list, 1)

        row = QHBoxLayout()
        b_import = QPushButton("导入所选 HTML")
        b_import.setObjectName("Primary")
        b_import.clicked.connect(self.accept)
        b_open = QPushButton("打开所在目录")
        b_open.clicked.connect(self._open_selected_dir)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(self.reject)
        row.addWidget(b_import)
        row.addWidget(b_open)
        row.addStretch(1)
        row.addWidget(b_close)
        lay.addLayout(row)

    def set_candidates(self, candidates: list[Path]) -> None:
        self.candidate_list.clear()
        for path in candidates:
            item = QListWidgetItem(f"{path.name}  —  {path}")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.candidate_list.addItem(item)
        if not candidates:
            item = QListWidgetItem("尚未找到导出的 HTML；请在浏览器里导出后再打开本窗口。")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.candidate_list.addItem(item)

    def selected_path(self) -> Path | None:
        items = self.candidate_list.selectedItems()
        if not items:
            return None
        value = items[0].data(Qt.ItemDataRole.UserRole)
        return Path(value) if value else None

    def _open_selected_dir(self) -> None:
        path = self.selected_path()
        if path is None:
            return
        import os
        os.startfile(str(path.parent))  # noqa: S606


class GlobalSearchDialog(QDialog):
    """跨所有已载入书签源的搜索结果窗口。"""

    def __init__(self, search_fn, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("全局书签搜索")
        self.resize(880, 520)
        self.search_fn = search_fn

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("名称或网址关键字…")
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("文件夹路径包含…（可选）")
        self.range_combo = QComboBox()
        for value, label in ((0, "全部时间"), (7, "近 7 天"),
                             (30, "近 30 天"), (365, "近一年")):
            self.range_combo.addItem(label, value)
        btn = QPushButton("搜索")
        btn.setObjectName("Primary")
        btn.clicked.connect(self.search)
        self.keyword.returnPressed.connect(self.search)
        self.folder.returnPressed.connect(self.search)
        top.addWidget(self.keyword, 2)
        top.addWidget(self.folder, 2)
        top.addWidget(self.range_combo)
        top.addWidget(btn)
        lay.addLayout(top)

        self.results = QTreeWidget()
        self.results.setColumnCount(5)
        self.results.setHeaderLabels(["来源", "名称", "网址", "文件夹路径", "加入时间"])
        self.results.setUniformRowHeights(True)
        self.results.itemDoubleClicked.connect(self._open_item)
        lay.addWidget(self.results, 1)

        self.count_label = QLabel("输入关键字后点击搜索；双击结果可用浏览器打开。")
        self.count_label.setObjectName("CardHint")
        lay.addWidget(self.count_label)

    def search(self) -> None:
        rows = self.search_fn(self.keyword.text().strip(),
                              self.folder.text().strip(),
                              int(self.range_combo.currentData() or 0)) or []
        self.results.clear()
        for row in rows:
            item = QTreeWidgetItem([
                row.get("source", ""), row.get("name", ""), row.get("url", ""),
                row.get("folder", ""), row.get("date", "")])
            item.setData(2, Qt.ItemDataRole.UserRole, row.get("url", ""))
            self.results.addTopLevelItem(item)
        self.results.resizeColumnToContents(0)
        self.results.resizeColumnToContents(3)
        self.count_label.setText(f"找到 {len(rows)} 条书签")

    def _open_item(self, item: QTreeWidgetItem, _column: int) -> None:
        url = item.data(2, Qt.ItemDataRole.UserRole)
        if url:
            browsers.open_url(url)


class BackupCompareDialog(QDialog):
    """对比两份备份快照的书签 URL 差异。"""

    def __init__(self, old_name: str, new_name: str, added: set[str],
                 removed: set[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("备份快照对比")
        self.resize(620, 420)
        self.added = set(added)
        self.removed = set(removed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        head = QLabel(f"{old_name}  →  {new_name}")
        head.setStyleSheet("font-weight: 600; font-size: 14px;")
        lay.addWidget(head)
        lay.addWidget(QLabel(f"新增 {len(added)} 条 · 删除 {len(removed)} 条"))

        def block(title: str, urls: set[str]) -> str:
            ordered = sorted(urls)
            shown = "\n".join("  · " + url for url in ordered[:12])
            if len(ordered) > 12:
                shown += f"\n  · …另有 {len(ordered) - 12} 条"
            return f"{title}：\n{shown or '  （无）'}"

        detail = QLabel(block("新增", added) + "\n\n" + block("删除", removed))
        detail.setWordWrap(True)
        lay.addWidget(detail, 1)

        buttons = QDialogButtonBox()
        buttons.addButton("关闭", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class BackupDialog(QDialog):
    """备份与恢复：列出自动备份，可恢复到指定浏览器。"""

    def __init__(self, backup_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("备份与恢复")
        self.resize(760, 480)
        self.backup_dir = backup_dir
        self.restore_target: Path | None = None
        self.compare_request: tuple[Path, Path] | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        head = QLabel(f"备份目录：{backup_dir}\n"
                      "每次导入、清空、删除前都会自动备份目标书签文件；"
                      "选择一份备份后，可恢复到当前选中的浏览器。")
        head.setObjectName("CardHint")
        head.setWordWrap(True)
        lay.addWidget(head)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["备份文件", "来源", "大小", "时间"])
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        b_open = QPushButton("打开备份目录")
        b_open.clicked.connect(self._open_dir)
        b_refresh = QPushButton("刷新列表")
        b_refresh.clicked.connect(self.reload)
        row.addWidget(b_open)
        row.addWidget(b_refresh)
        self.compare_btn = QPushButton("对比两份备份")
        self.compare_btn.setEnabled(False)
        self.compare_btn.clicked.connect(self._compare)
        row.addWidget(self.compare_btn)
        row.addStretch(1)
        self.restore_btn = QPushButton("恢复到选中浏览器")
        self.restore_btn.setObjectName("Primary")
        self.restore_btn.setEnabled(False)
        self.restore_btn.clicked.connect(self._restore)
        row.addWidget(self.restore_btn)
        lay.addLayout(row)

        def on_selection() -> None:
            self.restore_btn.setEnabled(bool(self.tree.selectedItems()))
            self.compare_btn.setEnabled(len(self.tree.selectedItems()) == 2)

        self.tree.itemSelectionChanged.connect(on_selection)
        self.reload()

    def reload(self) -> None:
        self.tree.clear()
        if not self.backup_dir.exists():
            return
        files = sorted(self.backup_dir.glob("*.bak"), key=lambda p: p.stat().st_mtime,
                       reverse=True)
        for path in files:
            stat = path.stat()
            item = QTreeWidgetItem([
                path.name, str(path.parent.name), f"{stat.st_size / 1024:.1f} KB",
                fmt_time(int(stat.st_mtime))])
            item.setData(0, Qt.ItemDataRole.UserRole, str(path))
            self.tree.addTopLevelItem(item)
        self.tree.resizeColumnToContents(2)

    def _open_dir(self) -> None:
        import os
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(self.backup_dir))  # noqa: S606

    def _compare(self) -> None:
        items = self.tree.selectedItems()
        if len(items) < 2:
            return
        # 列表按时间倒序：第一项是较新快照，第二项是较旧快照。
        self.compare_request = (
            Path(items[1].data(0, Qt.ItemDataRole.UserRole)),
            Path(items[0].data(0, Qt.ItemDataRole.UserRole)),
        )

    def _restore(self) -> None:
        items = self.tree.selectedItems()
        if items:
            self.restore_target = Path(items[0].data(0, Qt.ItemDataRole.UserRole))
            self.accept()


def _all_items(tree: QTreeWidget):
    """深度优先遍历树里的所有 QTreeWidgetItem。"""
    def walk(item: QTreeWidgetItem):
        yield item
        for i in range(item.childCount()):
            yield from walk(item.child(i))

    root = tree.invisibleRootItem()
    for i in range(root.childCount()):
        yield from walk(root.child(i))


def _divider():
    from PyQt6.QtWidgets import QFrame
    line = QFrame()
    line.setObjectName("Divider")
    line.setFixedHeight(1)
    return line
