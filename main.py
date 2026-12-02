# -*- coding: utf-8 -*-
"""书签管理器 —— 阶段一：真实扫描 + 读取 + HTML 导入导出 + 编辑 + 校验。

已完成：
  * 自动扫描系统盘与非系统盘的所有已知浏览器（含加密内核识别）
  * 手动添加便携版 / 非常规目录浏览器
  * 读取 Chromium 系（含国产内核）与 Firefox 书签
  * HTML 书签导入（可勾选部分导入）/ 导出
  * 书签树编辑（增 / 改 / 删）、右键打开、链接有效性校验
  * 操作日志、窗口置顶、浅色 / 暗色主题

后续阶段：跨浏览器导入（覆盖 / 追加 + 备份恢复）、清空目标、加密书签解密写入。
"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from html import escape as html_escape
from pathlib import Path
from types import SimpleNamespace

from PyQt6.QtCore import QFileInfo, QPoint, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath, QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFileIconProvider, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenuBar, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QRadioButton, QSizePolicy, QSplitter, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core import browsers, html_io, paths, secure, validate
from core.model import Bookmark, fmt_time, make_root
from ui import dialogs as DLG
from ui import icons as ICON
from ui import theme as TH
from ui.favicon_loader import FaviconLoader
from ui.theme import C, stylesheet

APP_VERSION = "1.1.1 Build 20261202"
BACKUP_DIRNAME = "backups"


# ==========================================================================
# 小工具
# ==========================================================================
def ensure_cjk_font(app: QApplication) -> None:
    """离屏截图（QT_QPA_PLATFORM=offscreen）下系统字体库可能为空，中文全是方框。

    只在字体库为空时显式加载微软雅黑；正常桌面运行不受影响。
    """
    from PyQt6.QtGui import QFontDatabase

    if QFontDatabase.families():
        return
    for candidate in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc",
                      "C:/Windows/Fonts/simhei.ttf"):
        if QFontDatabase.addApplicationFont(candidate) != -1:
            families = QFontDatabase.applicationFontFamilies(0)
            if families:
                app.setFont(QFont(families[0], 9))
            return


def card(title: str = "", hint: str = "") -> tuple[QFrame, QVBoxLayout]:
    """创建一张卡片：返回 (卡片, 内容布局)。"""
    frame = QFrame()
    frame.setObjectName("Card")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(14, 12, 14, 13)
    outer.setSpacing(9)
    if title:
        head = QHBoxLayout()
        head.setSpacing(8)
        lab = QLabel(title)
        lab.setObjectName("CardTitle")
        head.addWidget(lab)
        head.addStretch(1)
        if hint:
            h = QLabel(hint)
            h.setObjectName("CardHint")
            head.addWidget(h)
        outer.addLayout(head)
    return frame, outer


def hline() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFixedHeight(1)
    return line


def letter_icon(text: str, color: str, size: int = 30) -> QIcon:
    """用首字母 + 品牌色生成圆形图标。"""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(0, 0, size - 1, size - 1)
    painter.setPen(QColor("#ffffff"))
    font = QFont("Microsoft YaHei UI", int(size * 0.44))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return QIcon(pix)


# 浏览器真实图标缓存：source(key) -> QIcon
_BROWSER_ICON_CACHE: dict[str, QIcon] = {}


def browser_icon(entry) -> QIcon:
    """取浏览器主程序（exe）的真实图标；找不到/提取失败时回退品牌色字母图标。

    * 通过 browsers._find_exe() 在注册表与常见安装路径里定位 exe；
    * 用 QFileIconProvider 读取 Windows 资源管理器里显示的同一枚图标；
    * HTML 文件源没有对应 exe，直接使用字母占位图标。
    """
    if entry.is_file_source or not entry.source or entry.source == "html":
        return letter_icon(entry.short, entry.color, 30)
    cached = _BROWSER_ICON_CACHE.get(entry.source)
    if cached is not None:
        return cached

    icon = QIcon()
    try:
        exe = browsers._find_exe(entry.source)
        if exe:
            icon = QFileIconProvider().icon(QFileInfo(exe))
    except Exception:  # noqa: BLE001 - 图标提取失败不应影响列表显示
        icon = QIcon()
    if icon.isNull():
        icon = letter_icon(entry.short, entry.color, 30)
    _BROWSER_ICON_CACHE[entry.source] = icon
    return icon


def site_icon(color: str, size: int = 16) -> QIcon:
    """地球图标。"""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.3)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    m = 1.5
    r = size - 2 * m
    p.drawEllipse(QRectF(m, m, r, r))
    p.drawLine(QRectF(m, size / 2, r, 0).topLeft(), QRectF(m, size / 2, r, 0).topRight())
    p.drawEllipse(QRectF(m + r * 0.28, m, r * 0.44, r))
    p.end()
    return QIcon(pix)


def folder_icon(color: str = "#f0b429", size: int = 16) -> QIcon:
    """文件夹图标。"""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    path = QPainterPath()
    path.moveTo(1.0, size - 3.0)
    path.lineTo(1.0, 3.0)
    path.lineTo(size * 0.42, 3.0)
    path.lineTo(size * 0.56, 5.4)
    path.lineTo(size - 1.0, 5.4)
    path.lineTo(size - 1.0, size - 3.0)
    path.closeSubpath()
    p.drawPath(path)
    p.end()
    return QIcon(pix)


def pin_icon(color: str, size: int = 16) -> QIcon:
    """置顶图钉图标。"""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    path = QPainterPath()
    path.moveTo(size * 0.34, size * 0.10)
    path.lineTo(size * 0.66, size * 0.10)
    path.lineTo(size * 0.66, size * 0.30)
    path.lineTo(size * 0.80, size * 0.42)
    path.lineTo(size * 0.80, size * 0.54)
    path.lineTo(size * 0.20, size * 0.54)
    path.lineTo(size * 0.20, size * 0.42)
    path.lineTo(size * 0.34, size * 0.30)
    path.closeSubpath()
    p.drawPath(path)
    p.drawRect(QRectF(size * 0.45, size * 0.54, size * 0.10, size * 0.34))
    p.end()
    return QIcon(pix)


def theme_icon(dark: bool, size: int = 16) -> QIcon:
    """月亮（切暗色）/ 太阳（切浅色）图标。"""
    import math

    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if dark:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#a9b6cf"))
        path = QPainterPath()
        path.moveTo(size * 0.62, size * 0.08)
        path.arcTo(QRectF(size * 0.08, size * 0.08, size * 0.84, size * 0.84), 70, 220)
        path.arcTo(QRectF(size * 0.30, size * 0.02, size * 0.80, size * 0.80), 250, -160)
        path.closeSubpath()
        p.drawPath(path)
    else:
        p.setBrush(QColor("#f0b429"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(size * 0.28, size * 0.28, size * 0.44, size * 0.44))
        pen = QPen(QColor("#f0b429"))
        pen.setWidthF(1.4)
        p.setPen(pen)
        for i in range(8):
            a = math.radians(i * 45)
            x1 = size / 2 + math.cos(a) * size * 0.34
            y1 = size / 2 + math.sin(a) * size * 0.34
            x2 = size / 2 + math.cos(a) * size * 0.45
            y2 = size / 2 + math.sin(a) * size * 0.45
            p.drawLine(QPoint(int(x1), int(y1)), QPoint(int(x2), int(y2)))
    p.end()
    return QIcon(pix)


def status_icon(color: str, size: int = 14) -> QIcon:
    """状态圆点图标（校验结果列）。"""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pix)


def drive_label(path: Path) -> str:
    """判断所在盘：系统盘还是其他盘。"""
    system_drive = (os.environ.get("SystemDrive") or "C:").upper()
    letter = (path.drive or "").upper()
    if not letter:
        return "本地文件"
    return "系统盘" if letter == system_drive else f"其他盘 ({letter})"


# ==========================================================================
# 演示数据（--demo）
# --------------------------------------------------------------------------
# 截图 / 文档用的合成数据：名称与网址全部是公开站点的首页示例，
# **不读取任何真实浏览器文件**，因此产物可以安全地放进 README 或官网。
# ==========================================================================
#: 演示用站点池：(显示名, 网址)，均为公开站点首页，不含任何个人信息
_DEMO_POOL: tuple[tuple[str, str], ...] = (
    ("豆瓣", "https://www.douban.com/"),
    ("微博", "https://weibo.com/"),
    ("掘金", "https://juejin.cn/"),
    ("V2EX", "https://www.v2ex.com/"),
    ("CSDN", "https://www.csdn.net/"),
    ("博客园", "https://www.cnblogs.com/"),
    ("InfoQ", "https://www.infoq.cn/"),
    ("36 氪", "https://36kr.com/"),
    ("小红书", "https://www.xiaohongshu.com/"),
    ("少数派", "https://sspai.com/"),
    ("知乎", "https://www.zhihu.com/"),
    ("SegmentFault", "https://segmentfault.com/"),
)


def _demo_site(name: str, url: str, days_ago: int = 3) -> Bookmark:
    """演示书签：时间取“N 天前”，避免所有条目时间戳一模一样。"""
    return Bookmark(name=name, url=url,
                    date_added=int(time.time()) - days_ago * 86_400 - 3_600)


def demo_tree() -> Bookmark:
    """主演示树：5 个分类文件夹 + 1 条散放书签，共 17 条（全部公开站点）。"""
    root = make_root("书签栏", source="demo")
    stamp = int(time.time()) - 30 * 86_400
    groups: tuple[tuple[str, tuple[tuple[str, str, int], ...]], ...] = (
        ("开发", (
            ("GitHub", "https://github.com/", 3),
            ("MDN Web 文档", "https://developer.mozilla.org/zh-CN/", 5),
            ("Python 3 文档", "https://docs.python.org/zh-cn/3/", 8),
            ("Can I use", "https://caniuse.com/", 12),
        )),
        ("设计", (
            ("Figma", "https://www.figma.com/", 2),
            ("Coolors 配色", "https://coolors.co/", 9),
            ("Google Fonts", "https://fonts.google.com/", 15),
        )),
        ("阅读", (
            ("少数派", "https://sspai.com/", 1),
            ("阮一峰的网络日志", "https://www.ruanyifeng.com/blog/", 6),
            ("Hacker News", "https://news.ycombinator.com/", 11),
        )),
        ("常用", (
            ("百度", "https://www.baidu.com/", 20),
            ("哔哩哔哩", "https://www.bilibili.com/", 21),
            ("知乎", "https://www.zhihu.com/", 22),
        )),
        ("其他书签", (
            ("PyQt6 参考手册",
             "https://www.riverbankcomputing.com/static/Docs/PyQt6/", 4),
            ("Rust 程序设计语言", "https://kaisery.github.io/trpl-zh-cn/", 7),
            ("SQLite 文档", "https://www.sqlite.org/docs.html", 13),
        )),
    )
    for folder_name, items in groups:
        folder = Bookmark(name=folder_name, date_added=stamp)
        for site_name, url, days in items:
            folder.add_child(_demo_site(site_name, url, days))
        root.add_child(folder)
    root.add_child(_demo_site("书签管理器 · GitHub",
                              "https://github.com/nuniao/BookMarkManager", 0))
    return root


def _demo_small_tree(count: int, start: int = 0) -> Bookmark:
    """其他书签源的演示树：一个“收藏夹”装 count 条公开站点。"""
    root = make_root("书签栏", source="demo")
    folder = Bookmark(name="收藏夹", date_added=int(time.time()) - 40 * 86_400)
    for i in range(count):
        name, url = _DEMO_POOL[(start + i) % len(_DEMO_POOL)]
        folder.add_child(_demo_site(name, url, i * 3 % 20 + 1))
    root.add_child(folder)
    return root


def _backup_kind_matches(kind: str, path: Path) -> bool:
    """备份文件与目标类型是否匹配。

    Firefox 的书签库是 SQLite（文件头 "SQLite format 3"），Chromium 系是
    JSON（含加密/压缩形态）。旧实现不做校验，把一份 JSON 备份恢复到
    places.sqlite 上会让 Firefox 直接读不到书签。
    """
    try:
        with path.open("rb") as handle:
            head = handle.read(15)
    except OSError:
        return False
    is_sqlite = head == b"SQLite format 3"
    return is_sqlite if kind == "firefox" else not is_sqlite


# ==========================================================================
# 浏览器条目（界面用的统一数据）
# ==========================================================================
@dataclass
class BrowserEntry:
    """界面列表里的一项：一个 Profile，或一个 HTML 文件。"""

    name: str
    color: str
    source: str
    kind: str
    profile: object = None
    html_path: Path | None = None
    sites: int = 0
    folders: int = 0
    encrypted: bool = False
    readable: bool = True
    error: str = ""
    version: str = ""
    location: str = ""
    tree: Bookmark | None = field(default=None, repr=False)
    dirty: bool = False          # 内存中的书签树是否已有未写回的修改

    @property
    def short(self) -> str:
        return (self.name or "?")[:1].upper()

    @property
    def path(self) -> str:
        if self.html_path is not None:
            return str(self.html_path)
        if self.profile is not None:
            return str(self.profile.bookmark_file)
        return ""

    @property
    def key(self) -> tuple[str, str, str, str]:
        """跨扫描稳定标识：重扫会重建 BrowserEntry，不能用对象身份匹配。"""
        if self.html_path is not None:
            return ("html", str(self.html_path), "", "")
        if self.profile is not None:
            return ("profile", self.source,
                    str(getattr(self.profile, "profile_dir", "")),
                    str(getattr(self.profile, "profile_name", "")))
        return ("entry", self.source, self.name, self.path)

    @property
    def is_file_source(self) -> bool:
        return self.html_path is not None

    def subtitle(self) -> str:
        bits = []
        if self.location:
            bits.append(self.location)
        if self.version:
            bits.append(self.version)
        return " · ".join(bits) or self.source


class ElidedLabel(QLabel):
    """长文本按可用宽度省略显示（尾部 …），完整内容保留在 tooltip。

    QLabel 默认对超宽文本是直接裁切，会从字符中间断开（如“加密存储 · 已”），
    看起来像控件被压坏。这里改为绘制省略号，并把完整文本放进 tooltip 备查。
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = ""
        # 横向 Ignored：宽窄完全由布局分配，避免省略后的 sizeHint 反过来影响布局
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 - 覆盖 Qt 命名
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        self._apply_elide()

    def text(self) -> str:  # noqa: N802 - 对外仍返回完整文本
        return self._full_text

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_elide()          # 主题 QSS 应用后字体会变，需要重新测量

    def _apply_elide(self) -> None:
        width = self.contentsRect().width()
        if width <= 0:
            super().setText(self._full_text)
            return
        super().setText(self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, width))


class BrowserRow(QWidget):
    """浏览器列表里的一行。"""

    def __init__(self, entry: BrowserEntry) -> None:
        super().__init__()
        self.entry = entry
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 10, 6)
        lay.setSpacing(9)

        icon = QLabel()
        icon.setPixmap(browser_icon(entry).pixmap(30, 30))
        icon.setFixedSize(30, 30)
        lay.addWidget(icon)

        col = QVBoxLayout()
        col.setSpacing(1)
        self.name_label = QLabel(entry.name)
        self.name_label.setStyleSheet("font-weight: 600;")
        self.sub_label = QLabel(entry.subtitle())
        self.sub_label.setToolTip(entry.path)
        self.style_sub()
        col.addWidget(self.name_label)
        col.addWidget(self.sub_label)
        lay.addLayout(col, 1)

        col2 = QVBoxLayout()
        col2.setSpacing(2)
        col2.setAlignment(Qt.AlignmentFlag.AlignRight)
        text = f"{entry.sites} 条" if entry.readable else "— 条"
        badge = QLabel(text)
        badge.setObjectName("Badge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col2.addWidget(badge)
        if entry.encrypted:
            lock = QLabel("加密")
            lock.setObjectName("BadgeWarn")
            lock.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lock.setToolTip("书签以加密形式存储；软件会自动尝试解密读取"
                            + (f"\n{entry.error}" if entry.error else ""))
            col2.addWidget(lock)
        elif not entry.readable:
            bad = QLabel("不可读")
            bad.setObjectName("BadgeWarn")
            bad.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bad.setToolTip(entry.error)
            col2.addWidget(bad)
        lay.addLayout(col2)

    def style_sub(self) -> None:
        self.sub_label.setStyleSheet(f"color: {C.TEXT_MUTED}; font-size: 11px;")

    def apply_palette(self) -> None:
        self.style_sub()

# ==========================================================================
# 主窗口
# ==========================================================================


class MainWindow(QMainWindow):
    log_signal = pyqtSignal(str, str)
    scan_done = pyqtSignal(object)
    load_done = pyqtSignal(int, object, str)
    check_done = pyqtSignal(object)
    check_progress = pyqtSignal(int, int)
    html_parsed = pyqtSignal(int, str, object, int, str)

    def __init__(self, auto_scan: bool = True, demo: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("书签管理器")
        # 尺寸：默认高度要能完整容纳左栏（浏览器列表 + 导入卡片）与底部日志；
        # 同时不超过当前屏幕可用高度，避免在 1080p 这类屏幕上超出边界。
        want_w, want_h = 1400, 960
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            want_w = min(want_w, max(1200, avail.width() - 80))
            want_h = min(want_h, max(840, avail.height() - 80))
        self.resize(want_w, want_h)
        self.setMinimumSize(1200, 880)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._center_on_screen()
        # 窗口图标：任务栏与 Alt+Tab 用的小尺寸图标（app.ico 内含 16~256 全尺寸）
        icon = ICON.app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)

        self._drag_pos: QPoint | None = None
        self._style_rules: list = []
        self.theme_name = TH.tokens().name
        self.base_dir = paths.app_dir()
        self.work_dir = paths.data_dir()
        self.backup_dir = paths.backup_dir()
        self.entries: list[BrowserEntry] = []
        self._browser_rows: list[BrowserRow] = []
        self.current: BrowserEntry | None = None
        self._load_seq = 0
        self._load_entries: dict[int, BrowserEntry] = {}     # token -> 目标条目
        self._load_callbacks: dict[int, object] = {}         # token -> 载入完成回调
        self._html_seq = 0
        self._tree_nodes: dict[int, Bookmark] = {}    # id(QTreeWidgetItem) -> Bookmark
        # favicon 异步加载：seq -> item 映射（用自增序号而非 id，避免重建树后串位）
        self._favicon_seq = 0
        self._favicon_items: dict[int, QTreeWidgetItem] = {}
        self._favicon_placeholder = site_icon(TH.tokens().LINK)
        self.favicon_loader = FaviconLoader(self, batch_size=6, interval_ms=250,
                                            timeout=4.0)
        self.favicon_loader.icon_ready.connect(self._on_favicon_ready)
        # 懒加载：只抓当前视口内的图标，滚动/展开时由防抖定时器补抓
        self._favicon_pending: dict[int, tuple[int, str]] = {}
        self._favicon_timer = QTimer(self)
        self._favicon_timer.setSingleShot(True)
        self._favicon_timer.setInterval(80)
        self._favicon_timer.timeout.connect(self._schedule_visible_favicons)
        self.status_filter = "all"
        self._check_results: dict[str, validate.CheckResult] = {}
        self._checking = False
        self._check_stop: threading.Event | None = None
        self._check_lock: dict[str, object] | None = None
        self._scan_running = False
        self._menu_actions: dict[str, QAction] = {}

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_titlebar())
        outer.addWidget(self._build_menubar())
        outer.addWidget(self._build_body(), 1)
        outer.addWidget(self._build_log_panel())
        outer.addWidget(self._build_statusbar())

        self.log_signal.connect(self.append_log)
        self.scan_done.connect(self._on_scan_done)
        self.load_done.connect(self._on_load_done)
        self.check_done.connect(self._on_check_done)
        self.check_progress.connect(self._on_check_progress)
        self.html_parsed.connect(self._on_html_parsed)

        self.apply_theme(TH.tokens().name, announce=False)
        # 跟随系统主题：每 2 秒检查一次 Windows 深色/浅色设置
        self._system_theme_timer = QTimer(self)
        self._system_theme_timer.setInterval(2000)
        self._system_theme_timer.timeout.connect(self._poll_system_theme)
        self._system_theme_timer.start()
        self.append_log("info", f"书签管理器 v{APP_VERSION} 已启动")
        if demo:
            self.load_demo()          # 截图/文档演示：只用合成数据，绝不扫描真机
        elif auto_scan:
            self.start_scan()

    def _center_on_screen(self) -> None:
        """把主窗口居中到主显示器可用区域（自动避开任务栏 / Dock）。

        使用 primaryScreen().availableGeometry()：
          * 兼容多显示器——始终以系统主显示器为基准；
          * 坐标使用主屏在虚拟桌面中的实际原点，副屏在左/上方时也不会偏移；
          * 窗口大于可用区域时，保证左上角仍可见。
        """
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        w, h = self.width(), self.height()
        x = avail.left() + max(0, (avail.width() - w) // 2)
        y = avail.top() + max(0, (avail.height() - h) // 2)
        # 窗口比可用区域还大时，至少让左上角落在屏幕内
        x = max(avail.left(), min(x, avail.right() - w + 1))
        y = max(avail.top(), min(y, avail.bottom() - h + 1))
        self.move(x, y)

    def showEvent(self, event) -> None:
        """首次显示时再校正一次，覆盖 DPI / 布局导致的尺寸变化。"""
        super().showEvent(event)
        if not getattr(self, "_centered_once", False):
            self._centered_once = True
            self._center_on_screen()
            # 布局在 show 后可能把窗口撑到最小尺寸，延迟到事件循环再校正一次
            QTimer.singleShot(0, self._center_on_screen)

    # ------------------------------------------------------------------
    # 主题
    # ------------------------------------------------------------------
    def style(self, widget: QWidget, sheet: str) -> QWidget:
        self._style_rules.append((widget, sheet))
        widget.setStyleSheet(sheet)
        return widget

    def apply_theme(self, name: str, announce: bool = True) -> None:
        self.theme_name = TH.set_theme(name).name
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(stylesheet())
        for widget, sheet in self._style_rules:
            widget.setStyleSheet(sheet)
        for row in self._browser_rows:
            row.apply_palette()
        self._fill_tree()
        self._refresh_log_theme()
        dark = TH.tokens().dark
        following = TH.is_following_system()
        if hasattr(self, "_follow_action"):
            self._follow_action.setChecked(following)
        if hasattr(self, "theme_btn"):
            self.theme_btn.setIcon(self._theme_icon())
            if following:
                self.theme_btn.setToolTip(
                    f"当前跟随系统（{'深色' if dark else '浅色'}），点击可手动切换")
            else:
                self.theme_btn.setToolTip("切换到浅色主题" if dark else "切换到暗色主题")
        if hasattr(self, "pin_btn"):
            self.pin_btn.setIcon(self._pin_icon())
        if announce:
            mode = "跟随系统 · " if following else ""
            self.log_signal.emit(
                "info", "已切换到" + mode + ("暗色" if dark else "浅色") + "主题")

    def _pin_icon(self) -> QIcon:
        """置顶按钮图标：置顶时用强调色版本，否则用普通版本。"""
        name = "pin-hover" if self.pin_btn.isChecked() else "pin-normal"
        icon = ICON.icon(name)
        if icon.isNull():
            return pin_icon(C.ACCENT if self.pin_btn.isChecked() else C.TEXT_SUB)
        return icon

    def _toggle_theme(self) -> None:
        self.apply_theme("light" if TH.tokens().dark else "dark")

    def _toggle_follow_system(self, checked: bool) -> None:
        """开启/关闭“跟随系统深色/浅色”。"""
        if checked:
            self.apply_theme("system")
        else:
            self.apply_theme("light" if not TH.tokens().dark else "dark")

    def _poll_system_theme(self) -> None:
        """仅在跟随系统模式下，检测并应用系统主题变化。"""
        if TH.refresh_system_theme():
            self.apply_theme("system", announce=False)
            self.append_log(
                "info", f"检测到系统主题变化，已切换为{'暗色' if TH.tokens().dark else '浅色'}")

    def _refresh_log_theme(self) -> None:
        self._refresh_legend()
        entries = getattr(self, "_log_html", None)
        if not entries:
            return
        pal = TH.tokens()
        self.log_view.clear()
        for stamp, tag, level_color, text in entries:
            self.log_view.appendHtml(
                f'<span style="color:{pal.TEXT_MUTED}">[{stamp}]</span> '
                f'<span style="color:{level_color}">[{tag}]</span> '
                f'<span style="color:{pal.TEXT}">{text}</span>')
        if self.autoscroll.isChecked():
            self.log_view.verticalScrollBar().setValue(
                self.log_view.verticalScrollBar().maximum())

    # ------------------------------------------------------------------
    # 标题栏
    # ------------------------------------------------------------------
    def _build_titlebar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TitleBar")
        bar.setFixedHeight(46)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 10, 0)
        lay.setSpacing(10)

        logo = QLabel()
        logo.setObjectName("Logo")
        logo.setFixedSize(28, 28)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_path = paths.resource_dir() / "assets" / "icon_128.png"
        if not icon_path.exists():
            icon_path = paths.app_dir() / "assets" / "icon_128.png"
        if icon_path.exists():
            logo.setPixmap(QPixmap(str(icon_path)).scaled(
                28, 28, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        else:
            logo.setText("签")
            logo.setStyleSheet(
                f"background: {C.ACCENT}; color: #ffffff; font-size: 16px;"
                f" font-weight: 700; border-radius: 9px;")
        lay.addWidget(logo)

        title = QLabel("书签管理器")
        title.setObjectName("AppTitle")
        lay.addWidget(title)
        sub = QLabel("跨浏览器书签导入 / 导出 · 编辑 · 校验")
        sub.setObjectName("AppSubtitle")
        lay.addWidget(sub)
        lay.addStretch(1)

        for name, tip, slot in (
            ("scan", "重新扫描浏览器（F5）", self.start_scan),
            ("import", "从 HTML 文件导入书签", self.import_html),
            ("export", "导出书签到 HTML 文件", self.export_html),
            ("backup", "备份与恢复", self.open_backups),
        ):
            btn = QToolButton()
            btn.setObjectName("TitleIconBtn")
            glyph = {"scan": "⟳", "import": "⇩", "export": "⇧", "backup": "⛨"}[name]
            icon = ICON.icon(name)
            if icon.isNull():                 # 资源缺失时退回文字，保证按钮可用
                btn.setText(glyph)
            else:
                btn.setIcon(icon)
                btn.setIconSize(QSize(18, 18))
            btn.setToolTip(tip)
            btn.setFixedSize(30, 30)
            btn.clicked.connect(slot)
            lay.addWidget(btn)

        sep = QFrame()
        sep.setObjectName("VDivider")
        sep.setFixedWidth(1)
        sep.setFixedHeight(20)
        lay.addWidget(sep)

        self.pin_btn = QToolButton()
        self.pin_btn.setObjectName("WinBtn")
        pin = ICON.icon("pin")
        if pin.isNull():
            pin = pin_icon("#5c6679")
        self.pin_btn.setIcon(pin)
        self.pin_btn.setIconSize(QSize(17, 17))
        self.pin_btn.setCheckable(True)
        self.pin_btn.setFixedSize(30, 30)
        self.pin_btn.setToolTip("窗口置顶（保持在其他窗口最前面）")
        self.pin_btn.toggled.connect(self._toggle_always_on_top)
        lay.addWidget(self.pin_btn)

        self.theme_btn = QToolButton()
        self.theme_btn.setObjectName("WinBtn")
        self.theme_btn.setIcon(self._theme_icon())
        self.theme_btn.setIconSize(QSize(17, 17))
        self.theme_btn.setFixedSize(30, 30)
        self.theme_btn.setToolTip("切换到暗色主题")
        self.theme_btn.clicked.connect(self._toggle_theme)
        lay.addWidget(self.theme_btn)

        for text, tip, slot in (("—", "最小化", self.showMinimized),
                                ("☐", "最大化 / 还原", self._toggle_max),
                                ("✕", "关闭", self.close)):
            btn = QToolButton()
            btn.setObjectName("WinBtnClose" if text == "✕" else "WinBtn")
            btn.setText(text)
            btn.setToolTip(tip)
            btn.setFixedSize(30, 30)
            btn.clicked.connect(slot)
            lay.addWidget(btn)
            if text == "☐":
                self.max_btn = btn

        self._titlebar = bar
        bar.installEventFilter(self)
        return bar

    def eventFilter(self, obj, event):  # noqa: N802
        from PyQt6.QtCore import QEvent

        if obj is self._titlebar:
            if event.type() == QEvent.Type.MouseButtonPress and \
                    event.button() == Qt.MouseButton.LeftButton:
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            elif event.type() == QEvent.Type.MouseMove and self._drag_pos is not None:
                if not self.isMaximized():
                    self.move(event.globalPosition().toPoint() - self._drag_pos)
            elif event.type() == QEvent.Type.MouseButtonRelease:
                self._drag_pos = None
            elif event.type() == QEvent.Type.MouseButtonDblClick:
                self._toggle_max()
                return True
        return super().eventFilter(obj, event)

    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
            self.max_btn.setText("☐")
        else:
            self.showMaximized()
            self.max_btn.setText("❐")

    def _toggle_always_on_top(self, checked: bool) -> None:
        flags = self.windowFlags()
        if checked:
            self.setWindowFlags(flags | Qt.WindowType.WindowStaysOnTopHint)
        else:
            self.setWindowFlags(flags & ~Qt.WindowType.WindowStaysOnTopHint)
        self.show()
        self.pin_btn.setIcon(self._pin_icon())
        self.log_signal.emit("info", "窗口置顶已" + ("开启" if checked else "关闭"))

    # ------------------------------------------------------------------
    # 菜单
    # ------------------------------------------------------------------
    def _build_menubar(self) -> QMenuBar:
        bar = QMenuBar()
        bar.setFixedHeight(30)

        def act(menu, text, tip="", shortcut=None, slot=None):
            a = QAction(text, self)
            if tip:
                a.setStatusTip(tip)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.triggered.connect(slot or (lambda: self.log_signal.emit("info", f"[待实现] {text}")))
            menu.addAction(a)
            return a

        m_file = bar.addMenu("文件")
        self._menu_actions["import_html"] = act(
            m_file, "从 HTML 文件导入书签…", "选择部分书签导入", "Ctrl+O", self.import_html)
        self._menu_actions["export_html"] = act(
            m_file, "导出为 HTML 文件…", "导出当前书签树", "Ctrl+S", self.export_html)
        self._menu_actions["write"] = act(
            m_file, "写入浏览器（保存修改）…", "把内存中的改动写回文件", "Ctrl+W",
            self.write_current)
        m_file.addSeparator()
        act(m_file, "备份与恢复…", "查看 / 恢复自动备份", None, self.open_backups)
        m_file.addSeparator()
        act(m_file, "退出", slot=self.close)

        m_edit = bar.addMenu("编辑")
        self._menu_actions["add"] = act(
            m_edit, "添加书签…", "在选中文件夹下新增", "Ctrl+N", self.add_bookmark)
        self._menu_actions["edit"] = act(
            m_edit, "编辑选中的书签…", "修改名称或网址", "F2", self.edit_bookmark)
        self._menu_actions["delete"] = act(
            m_edit, "删除选中的书签…", "删除（先自动备份）", "Delete", self.delete_bookmarks)
        m_edit.addSeparator()
        act(m_edit, "在浏览器中打开…", "用源浏览器打开", "Ctrl+Enter", self.open_selected)
        act(m_edit, "复制网址", "复制到剪贴板", "Ctrl+C", self.copy_selected_url)

        m_tool = bar.addMenu("工具")
        self._menu_actions["scan"] = act(
            m_tool, "重新扫描浏览器", "自动扫描系统盘与非系统盘", "F5", self.start_scan)
        self._menu_actions["manual_add"] = act(
            m_tool, "手动添加浏览器…", "指定书签文件路径", None, self.add_browser_manual)
        m_tool.addSeparator()
        self._menu_actions["global_search"] = act(
            m_tool, "全局搜索书签…", "跨所有已载入书签源搜索名称/网址/文件夹路径",
            "Ctrl+Shift+F", self.open_global_search)
        self._menu_actions["validate"] = act(
            m_tool, "校验书签有效性", "批量检测链接是否可访问（运行时再次按下可取消）",
            "F6", self.validate_all)
        self._menu_actions["filter_bad"] = act(
            m_tool, "只看失效书签", "按上次校验结果筛选失效链接", None,
            self.filter_bad_bookmarks)
        self._menu_actions["archive_bad"] = act(
            m_tool, "归档失效书签…", "把当前书签源中的失效链接移动到“失效归档”文件夹",
            None, self.archive_bad_bookmarks)
        self._menu_actions["export_bad"] = act(
            m_tool, "导出失效清单…", "把失效链接导出为 TSV 文件", None,
            self.export_bad_list)
        self._menu_actions["recheck_bad"] = act(
            m_tool, "重新校验失效链接", "仅重测上次被标记为失效的网址", None,
            self.recheck_bad_links)
        self._menu_actions["clear"] = act(
            m_tool, "清空目标浏览器书签…", "危险操作，需二次确认", None, self.clear_target)
        m_tool.addSeparator()
        act(m_tool, "加密书签诊断…", "对加密书签文件尝试解密并输出报告", None,
            self.diagnose_encrypted)
        self._menu_actions["export_guide"] = act(
            m_tool, "加密浏览器导出引导…", "检测浏览器导出的 HTML 并引导导入",
            None, self.guide_encrypted_export)
        act(m_tool, "切换浅色 / 暗色主题", "切换界面主题", "Ctrl+T", self._toggle_theme)
        a_follow = act(m_tool, "跟随系统深色 / 浅色",
                       "主题随 Windows 的深色/浅色设置自动切换", None,
                       self._toggle_follow_system)
        a_follow.setCheckable(True)
        a_follow.setChecked(TH.is_following_system())
        self._follow_action = a_follow

        m_help = bar.addMenu("帮助")
        act(m_help, "使用说明", slot=self.show_help)
        act(m_help, "关于书签管理器", slot=self.show_about)
        return bar

    # ------------------------------------------------------------------
    # 主体
    # ------------------------------------------------------------------
    def _build_body(self) -> QWidget:
        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(8)
        body.setContentsMargins(12, 12, 12, 8)
        body.addWidget(self._build_left())
        body.addWidget(self._build_center())
        body.addWidget(self._build_right())
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setStretchFactor(2, 0)
        body.setSizes([384, 610, 384])
        return body

    def _build_left(self) -> QWidget:
        wrap = QWidget()
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        self.stat_row = self._stat_row()
        col.addWidget(self.stat_row)
        col.addWidget(self._browser_card(1))
        col.addWidget(self._transfer_card())
        wrap.setMinimumWidth(352)
        wrap.setMaximumWidth(478)
        return wrap

    def resizeEvent(self, event) -> None:  # noqa: N802
        """窗口不够高时收起顶部统计卡，保证浏览器列表与导入区完整可见。

        阈值取 900 而不是最小窗口高度 880：880 时统计卡还占着 60px，
        浏览器列表会被压到最小高度以下、与下方按钮叠在一起。
        """
        super().resizeEvent(event)
        if hasattr(self, "stat_row"):
            self.stat_row.setVisible(self.height() >= 900)

    def _theme_icon(self) -> QIcon:
        """主题按钮图标：当前浅色显示"月亮"，当前暗色显示"太阳"。"""
        name = "sun" if TH.tokens().dark else "moon"
        icon = ICON.icon(name)
        return theme_icon(TH.tokens().dark) if icon.isNull() else icon

    def _stat_row(self) -> QWidget:
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self._stat_values: list[tuple[QLabel, str]] = []
        for i, (name, unit, key) in enumerate((("浏览器", "个", "browsers"),
                                               ("书签总数", "条", "bookmarks"),
                                               ("自动备份", "份", "backups"))):
            f = QFrame()
            f.setObjectName("Card")
            f.setFixedHeight(48)
            v = QVBoxLayout(f)
            v.setContentsMargins(11, 5, 11, 6)
            v.setSpacing(0)
            lab = QLabel(name)
            self.style(lab, f"color: {C.TEXT_MUTED}; font-size: 11px;")
            row = QHBoxLayout()
            row.setSpacing(3)
            num = QLabel("0")
            row.addWidget(num)
            u = QLabel(unit)
            self.style(u, f"color: {C.TEXT_MUTED}; font-size: 11px;")
            row.addWidget(u, 0, Qt.AlignmentFlag.AlignBottom)
            row.addStretch(1)
            v.addWidget(lab)
            v.addLayout(row)
            grid.addWidget(f, 0, i)
            grid.setColumnStretch(i, 1)
            self._stat_values.append((num, key))
        grid.setColumnStretch(3, 0)
        self._recolor_stats()
        return box

    def _recolor_stats(self) -> None:
        colors = {"browsers": C.ACCENT, "bookmarks": C.OK, "backups": "#8B5CF6"}
        for label, key in getattr(self, "_stat_values", []):
            self.style(label, f"color: {colors[key]}; font-size: 17px; font-weight: 700;")

    def set_stat(self, key: str, value: str) -> None:
        for label, k in getattr(self, "_stat_values", []):
            if k == key:
                label.setText(value)

    def _browser_card(self, stretch: int = 0) -> QWidget:
        frame, lay = card("已识别的浏览器", "自动扫描 + 手动添加")
        self.browser_list = QListWidget()
        self.browser_list.setObjectName("BrowserList")
        self.browser_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.browser_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.browser_list.setMinimumHeight(150)
        self.browser_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.browser_list.currentItemChanged.connect(self._on_browser_changed)
        self.browser_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.browser_list.customContextMenuRequested.connect(self._browser_list_menu)
        lay.addWidget(self.browser_list, stretch)

        lay.addWidget(hline())
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.scan_btn = QPushButton("重新扫描")
        scan_icon = ICON.icon("scan")
        if not scan_icon.isNull():
            self.scan_btn.setIcon(scan_icon)
            self.scan_btn.setIconSize(QSize(15, 15))
        else:
            self.scan_btn.setText("⟳  重新扫描")
        self.scan_btn.clicked.connect(self.start_scan)
        b_add = QPushButton("手动添加")
        add_icon = ICON.icon("add")
        if add_icon.isNull():
            b_add.setText("＋  手动添加")
        else:
            b_add.setIcon(add_icon)
            b_add.setIconSize(QSize(15, 15))
        b_add.clicked.connect(self.add_browser_manual)
        btns.addWidget(self.scan_btn)
        btns.addWidget(b_add)
        lay.addLayout(btns)

        # 导入 / 导出 / 移除导入：三个紧凑按钮并排在同一行
        io_row = QHBoxLayout()
        io_row.setSpacing(6)

        def io_button(text: str, icon_name: str, tip: str, slot) -> QPushButton:
            b = QPushButton(text)
            b.setObjectName("Mini")
            icon = ICON.icon(icon_name)
            if not icon.isNull():
                b.setIcon(icon)
                b.setIconSize(QSize(14, 14))
            b.setToolTip(tip)
            b.clicked.connect(slot)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            return b

        self.export_html_btn = io_button(
            "导出HTML", "export", "把当前书签源导出为 HTML 文件", self.export_html)
        self.import_html_btn = io_button(
            "导入HTML", "import", "选择 HTML 书签文件，可勾选部分条目导入", self.import_html)
        self.remove_import_btn = io_button(
            "移除导入", "remove",
            "从列表中移除当前选中的已导入 HTML 文件（不会删除原文件）",
            self.remove_imported_html)
        for btn in (self.import_html_btn, self.export_html_btn, self.remove_import_btn):
            io_row.addWidget(btn, 1)
        lay.addLayout(io_row)
        return frame

    def _transfer_card(self) -> QWidget:
        frame, lay = card("导入 / 导出", "自动备份可恢复")
        lay.setSpacing(7)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(10)
        grid.setRowMinimumHeight(0, 32)
        grid.setRowMinimumHeight(1, 32)

        def tag(text: str) -> QLabel:
            lab = QLabel(text)
            self.style(lab, f"color: {C.TEXT_SUB}; font-size: 12px;")
            lab.setFixedWidth(46)
            return lab

        self.src_combo = QComboBox()
        self.src_combo.setMinimumHeight(32)
        self.src_combo.setToolTip("作为数据来源的浏览器 / HTML 文件")
        self.dst_combo = QComboBox()
        self.dst_combo.setMinimumHeight(32)
        self.dst_combo.setToolTip("书签将被写入的浏览器")
        self.src_combo.currentIndexChanged.connect(self._refresh_transfer_hint)
        self.dst_combo.currentIndexChanged.connect(self._refresh_transfer_hint)

        grid.addWidget(tag("源"), 0, 0)
        grid.addWidget(self.src_combo, 0, 1)
        grid.addWidget(tag("目标"), 1, 0)
        grid.addWidget(self.dst_combo, 1, 1)
        grid.addWidget(tag("模式"), 2, 0)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        # 两个导入模式单独占一整行（放在下拉框下方的窄列里会显示不全）
        modes = QHBoxLayout()
        modes.setSpacing(18)
        modes.setContentsMargins(0, 2, 0, 0)
        self.rb_overwrite = QRadioButton("覆盖导入")
        self.rb_overwrite.setChecked(True)
        self.rb_overwrite.setMinimumHeight(26)
        self.rb_overwrite.setToolTip("覆盖导入（默认）：先自动备份目标浏览器书签，再整体替换，可一键恢复")
        self.rb_append = QRadioButton("追加导入")
        self.rb_append.setMinimumHeight(26)
        self.rb_append.setToolTip("追加导入：保留目标浏览器已有书签，新书签合并进去，同名文件夹自动合并")
        modes.addWidget(self.rb_overwrite)
        modes.addWidget(self.rb_append)
        modes.addStretch(1)
        # 用一个透明容器承载，保持与其它行左对齐
        mode_box = QWidget()
        mode_box.setLayout(modes)
        lay.addWidget(mode_box)

        self.src_info = QLabel()
        self.dst_info = QLabel()
        self.style(self.src_info, f"color: {C.TEXT_MUTED}; font-size: 11px;")
        self.style(self.dst_info, f"color: {C.TEXT_MUTED}; font-size: 11px;")
        lay.addWidget(self.src_info)
        lay.addWidget(self.dst_info)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.import_btn = QPushButton("导入到目标浏览器")
        self.import_btn.setObjectName("Primary")
        self.import_btn.setToolTip("按所选模式把源书签导入目标浏览器（点击后二次确认）")
        self.import_btn.clicked.connect(self.import_to_target)
        self.clear_btn = QPushButton("清空目标书签")
        self.clear_btn.setObjectName("Danger")
        self.clear_btn.setToolTip("清空目标浏览器全部书签（二次确认 + 自动备份）")
        self.clear_btn.clicked.connect(self.clear_target)
        row.addWidget(self.import_btn, 1)
        row.addWidget(self.clear_btn, 1)
        lay.addLayout(row)

        # 内容全部就位后再锁死最小高度：避免窗口偏矮时 Qt 把行距挤到"下拉框重叠"
        frame.setMinimumHeight(lay.sizeHint().height())
        return frame

    def _build_center(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        frame = QFrame()
        frame.setObjectName("Card")
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)

        head = QFrame()
        head.setObjectName("HeaderBar")
        # 标题栏分两行：上行放标题与状态徽标，下行放操作按钮与搜索框。
        # 单行时按钮的最小宽度不可压缩，会把标题、徽标和搜索框一起挤到截断。
        head_lay = QVBoxLayout(head)
        head_lay.setContentsMargins(14, 10, 12, 10)
        head_lay.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        cap = QVBoxLayout()
        cap.setSpacing(1)
        self.tree_title = ElidedLabel("书签树")
        self.tree_title.setObjectName("CardTitle")
        self.tree_sub = ElidedLabel("正在扫描浏览器…")
        self.tree_sub.setObjectName("CardHint")
        cap.addWidget(self.tree_title)
        cap.addWidget(self.tree_sub)
        title_row.addLayout(cap, 1)
        self.lock_badge = QLabel("加密存储 · 自动解密")
        self.lock_badge.setObjectName("BadgeWarn")
        self.lock_badge.setVisible(False)
        self.lock_badge.setSizePolicy(QSizePolicy.Policy.Maximum,
                                      QSizePolicy.Policy.Preferred)
        title_row.addWidget(self.lock_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        head_lay.addLayout(title_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        for text, tip, slot in (("展开全部", "展开全部文件夹", lambda: self.tree.expandAll()),
                                ("折叠全部", "折叠全部文件夹", lambda: self.tree.collapseAll()),
                                ("全局搜索", "跨所有已载入书签源搜索（Ctrl+Shift+F）",
                                 self.open_global_search),
                                ("校验链接", "检测所有书签是否可访问（F6）", self.validate_all)):
            b = QPushButton(text)
            b.setObjectName("Mini")
            b.setToolTip(tip)
            b.clicked.connect(slot)
            action_row.addWidget(b)
        # 搜索框自己带伸缩因子（不再额外 addStretch）：空间够时贴右并加宽到
        # 360，空间不足时退回 160 的最小宽度，按钮始终保持自然尺寸。
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("搜索名称或网址…")
        # 最小宽度保证占位文字完整可见；窗口变宽时按最大宽度封顶
        self.search.setMinimumWidth(160)
        self.search.setMaximumWidth(360)
        self.search.setSizePolicy(QSizePolicy.Policy.Expanding,
                                  QSizePolicy.Policy.Fixed)
        self.search.textChanged.connect(self._on_search)
        action_row.addWidget(self.search, 1)
        head_lay.addLayout(action_row)
        inner.addWidget(head)

        ops = QFrame()
        ops_lay = QHBoxLayout(ops)
        ops_lay.setContentsMargins(12, 8, 12, 8)
        ops_lay.setSpacing(8)
        for text, tip, slot in (
            ("添加书签", "在选中的文件夹下新增书签（Ctrl+N）", self.add_bookmark),
            ("编辑", "编辑选中的书签（F2）", self.edit_bookmark),
            ("删除", "删除选中的书签（Delete）", self.delete_bookmarks),
            ("移动到", "把选中的书签移动到指定文件夹", self.move_selected_to_folder),
            ("导出选中", "把选中的书签导出为 HTML", self.export_selected),
        ):
            b = QPushButton(text)
            b.setObjectName("Mini")
            b.setToolTip(tip)
            b.clicked.connect(slot)
            ops_lay.addWidget(b)

        # 书签状态过滤：全部 / 有效 / 存疑 / 失效（下拉菜单，与工具栏同一行）
        ops_lay.addSpacing(6)
        self.status_filter_combo = QComboBox()
        self.status_filter_combo.setObjectName("FilterCombo")
        self.status_filter_combo.setFixedHeight(28)
        self.status_filter_combo.setMinimumWidth(92)
        self.status_filter_combo.setToolTip("按校验状态筛选书签")
        for key, label in (("all", "全部"), ("ok", "有效"),
                           ("warn", "存疑"), ("bad", "失效")):
            self.status_filter_combo.addItem(label, key)
        self.status_filter_combo.currentIndexChanged.connect(self._on_status_filter_combo)
        ops_lay.addWidget(self.status_filter_combo)

        ops_lay.addStretch(1)
        self.sel_label = QLabel("未选中条目")
        self.style(self.sel_label, f"color: {C.TEXT_MUTED}; font-size: 12px;")
        ops_lay.addWidget(self.sel_label)
        inner.addWidget(ops)
        inner.addWidget(hline())

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["名称", "网址", "添加时间", "状态"])
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        # 文件夹前的三角形由原生 branch 绘制（QSS 已提供主题化 SVG）；
        # 这里显式保证根装饰与可展开能力开启，点击三角即切换子项显隐。
        self.tree.setRootIsDecorated(True)
        self.tree.setItemsExpandable(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.itemSelectionChanged.connect(self._on_tree_selection)
        self.tree.itemDoubleClicked.connect(self._on_tree_double_click)
        # 懒加载 favicon：滚动或展开后，补抓新进入可见区域的图标
        self.tree.verticalScrollBar().valueChanged.connect(
            lambda _value: self._favicon_timer.start())
        self.tree.itemExpanded.connect(lambda _item: self._favicon_timer.start())
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setColumnWidth(0, 220)
        inner.addWidget(self.tree, 1)
        lay.addWidget(frame, 1)
        # 480 是标题栏“操作按钮 + 搜索框”一行不被压扁的下限；
        # 窗口最小 1200 时左右栏仍能各自保住自身最小宽度。
        wrap.setMinimumWidth(480)
        return wrap

    def _build_right(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        frame, inner = card("书签详情", "选中条目后可编辑")

        self.dt_hint = QLabel("在上方书签树中选择一条书签")
        self.style(self.dt_hint, f"color: {C.TEXT_MUTED}; font-size: 12px;")
        self.dt_hint.setWordWrap(True)
        inner.addWidget(self.dt_hint)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(7)

        def row(idx: int, label: str, widget: QWidget) -> None:
            lab = QLabel(label)
            self.style(lab, f"color: {C.TEXT_SUB}; font-size: 12px;")
            grid.addWidget(lab, idx, 0)
            grid.addWidget(widget, idx, 1)

        self.ed_name = QLineEdit()
        self.ed_url = QLineEdit()
        self.ed_folder = QComboBox()
        self.ed_time = QLineEdit()
        self.ed_time.setReadOnly(True)
        row(0, "名称", self.ed_name)
        row(1, "网址", self.ed_url)
        row(2, "所在文件夹", self.ed_folder)
        row(3, "添加时间", self.ed_time)
        grid.setColumnStretch(1, 1)
        inner.addLayout(grid)

        st = QHBoxLayout()
        st.setSpacing(6)
        lab = QLabel("有效性")
        self.style(lab, f"color: {C.TEXT_SUB}; font-size: 12px;")
        self.valid_badge = QLabel("未校验")
        self.valid_badge.setObjectName("Badge")
        self.check_btn = QPushButton("校验此链接")
        self.check_btn.setObjectName("Mini")
        self.check_btn.clicked.connect(self.validate_selected)
        st.addWidget(lab)
        st.addWidget(self.valid_badge)
        st.addStretch(1)
        st.addWidget(self.check_btn)
        inner.addLayout(st)

        inner.addWidget(hline())
        self.btn_open = QPushButton("在浏览器中打开")
        self.btn_save = QPushButton("保存修改")
        self.btn_save.setObjectName("Primary")
        self.btn_edit = QPushButton("启用编辑")
        self.btn_edit.setCheckable(True)
        self.btn_edit.toggled.connect(self._toggle_edit)
        self.btn_del = QPushButton("删除书签")
        self.btn_del.setObjectName("Danger")
        self.btn_open.clicked.connect(self.open_selected)
        self.btn_save.clicked.connect(self.save_detail)
        self.btn_del.clicked.connect(self.delete_bookmarks)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(8)
        g.addWidget(self.btn_open, 0, 0, 1, 2)
        g.addWidget(self.btn_edit, 1, 0)
        g.addWidget(self.btn_save, 1, 1)
        g.addWidget(self.btn_del, 2, 0, 1, 2)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        inner.addLayout(g)

        inner.addWidget(hline())
        tip = QLabel("提示：点“启用编辑”后可修改名称 / 网址 / 所在文件夹；\n"
                     "“文件 → 写入浏览器”会先自动备份再把改动写回书签文件。")
        self.style(tip, f"color: {C.TEXT_MUTED}; font-size: 11px;")
        tip.setWordWrap(True)
        inner.addWidget(tip)
        inner.addStretch(1)
        lay.addWidget(frame, 1)
        wrap.setMinimumWidth(320)
        wrap.setMaximumWidth(460)
        self._toggle_edit(False)
        return wrap

    def _build_log_panel(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("Card")
        frame.setMaximumHeight(180)
        frame.setMinimumHeight(104)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QFrame()
        head.setObjectName("HeaderBar")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(14, 7, 10, 7)
        hl.setSpacing(8)
        title = QLabel("操作日志")
        title.setObjectName("CardTitle")
        hl.addWidget(title)
        self._legend_labels: list[tuple[QLabel, str]] = []
        for key in ("success", "info", "warn", "error"):
            lab = QLabel()
            lab.setTextFormat(Qt.TextFormat.RichText)
            self._legend_labels.append((lab, key))
            hl.addWidget(lab)
        hl.addStretch(1)
        self.autoscroll = QPushButton("自动滚动：开")
        self.autoscroll.setObjectName("Mini")
        self.autoscroll.setCheckable(True)
        self.autoscroll.setChecked(True)
        self.autoscroll.toggled.connect(
            lambda on: self.autoscroll.setText("自动滚动：" + ("开" if on else "关")))
        b_clear = QPushButton("清空日志")
        b_clear.setObjectName("Mini")
        b_clear.clicked.connect(self._clear_log)
        b_export = QPushButton("导出日志")
        b_export.setObjectName("Mini")
        b_export.clicked.connect(self.export_log)
        for b in (self.autoscroll, b_clear, b_export):
            hl.addWidget(b)
        lay.addWidget(head)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("LogView")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        lay.addWidget(self.log_view, 1)
        return frame

    def _build_statusbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(30)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(10)
        self.status_text = QLabel("就绪")
        self.status_text.setObjectName("StatusText")
        lay.addWidget(self.status_text)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(150)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        lay.addWidget(self.progress)
        lay.addStretch(1)
        self.backup_label = QLabel(f"备份目录：{self.backup_dir}")
        self.backup_label.setObjectName("StatusMuted")
        lay.addWidget(self.backup_label)
        ver = QLabel(f"v{APP_VERSION}")
        ver.setObjectName("StatusMuted")
        lay.addWidget(ver)
        return bar

    # ==================================================================
    # 日志与状态
    # ==================================================================
    def append_log(self, level: str, text: str) -> None:
        pal = TH.tokens()
        color = {"success": pal.OK, "info": pal.ACCENT,
                 "warn": pal.WARN, "error": pal.ERR}.get(level, pal.TEXT_SUB)
        tag = {"success": "成功", "info": "信息", "warn": "警告", "error": "错误"}.get(level, "信息")
        stamp = datetime.now().strftime("%H:%M:%S")
        if not hasattr(self, "_log_html"):
            self._log_html: list[tuple[str, str, str, str]] = []
        self._log_html.append((stamp, tag, color, text))
        if len(self._log_html) > 3000:
            del self._log_html[:1000]
        # 转义后再拼 HTML：书签 URL / 错误信息里可能出现 <、>、&，
        # 旧实现直接拼接会破坏日志渲染（甚至把后续文本当成标签吞掉）。
        safe = html_escape(text)
        self.log_view.appendHtml(
            f'<span style="color:{pal.TEXT_MUTED}">[{stamp}]</span> '
            f'<span style="color:{color}">[{tag}]</span> '
            f'<span style="color:{pal.TEXT}">{safe}</span>')
        if self.autoscroll.isChecked():
            self.log_view.verticalScrollBar().setValue(
                self.log_view.verticalScrollBar().maximum())

    def _refresh_legend(self) -> None:
        pal = TH.tokens()
        colors = {"success": pal.OK, "info": pal.ACCENT, "warn": pal.WARN, "error": pal.ERR}
        names = {"success": "成功", "info": "信息", "warn": "警告", "error": "错误"}
        for lab, key in getattr(self, "_legend_labels", []):
            lab.setText(f'<span style="color:{colors[key]}">●</span> {names[key]}')
            self.style(lab, f"color: {pal.TEXT_MUTED}; font-size: 11px;")

    def _clear_log(self) -> None:
        self.log_view.clear()
        self._log_html = []

    def export_log(self) -> None:
        default = str(self.work_dir / f"日志_{datetime.now():%Y%m%d_%H%M%S}.txt")
        path, _ = QFileDialog.getSaveFileName(self, "导出日志", default, "文本文件 (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(self.log_view.toPlainText(), encoding="utf-8")
            self.append_log("success", f"日志已导出：{path}")
        except OSError as exc:
            self.append_log("error", f"日志导出失败：{exc}")

    def set_status(self, text: str, progress: int | None = None) -> None:
        self.status_text.setText(text)
        if progress is not None:
            self.progress.setValue(max(0, min(100, progress)))

    # ==================================================================
    # 扫描
    # ==================================================================
    def start_scan(self) -> None:
        if self._scan_running:
            self.append_log("warn", "扫描正在进行中，请稍候…")
            return
        if self._checking:
            self.append_log("warn", "校验进行中，完成前无法重新扫描浏览器")
            return
        # 扫描会重建 BrowserEntry，内存中尚未写回的编辑会随之丢失，先确认。
        # HTML 文件源会被原样保留（含其 tree），不受重扫影响，无需提示。
        dirty = [e.name for e in self.entries if e.dirty and not e.is_file_source]
        if dirty:
            names = "、".join(dirty[:3]) + ("…" if len(dirty) > 3 else "")
            answer = QMessageBox.question(
                self, "重新扫描",
                f"以下书签源有尚未写回的修改：\n{names}\n\n"
                "重新扫描会丢弃这些内存中的修改，是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                self.append_log("info", "已取消重新扫描（内存中的修改已保留）")
                return
        self._scan_running = True
        self.scan_btn.setEnabled(False)
        self.set_status("正在扫描浏览器书签…", 5)
        self.append_log("info", "开始扫描：注册表 + 已知目录 + 全部盘符（含非系统盘）")
        self.progress.setRange(0, 0)

        def work() -> None:
            try:
                hits = browsers.scan(stats=True, include_encrypted=True)
                self.scan_done.emit(hits)
            except Exception as exc:  # noqa: BLE001
                self.scan_done.emit(exc)

        threading.Thread(target=work, daemon=True).start()

    def _on_scan_done(self, payload) -> None:
        self._scan_running = False
        if not self._checking:
            self.scan_btn.setEnabled(True)
        self.progress.setRange(0, 100)
        if isinstance(payload, Exception):
            self.append_log("error", f"扫描失败：{type(payload).__name__}: {payload}")
            self.set_status("扫描失败", 0)
            return

        hits = payload
        entries: list[BrowserEntry] = []
        for hit in hits:
            for prof in hit.profiles:
                suffix = "" if prof.profile_name == "Default" else f" · {prof.profile_name}"
                entries.append(BrowserEntry(
                    name=f"{hit.spec.name}{suffix}",
                    color=hit.spec.color,
                    source=hit.spec.key,
                    kind="firefox" if hit.spec.fmt == "firefox-sqlite" else "chromium",
                    profile=prof,
                    sites=prof.sites,
                    folders=prof.folders,
                    encrypted=prof.encrypted,
                    readable=prof.readable,
                    error=prof.error,
                    location=drive_label(prof.bookmark_file),
                ))
        entries.extend(e for e in self.entries if e.is_file_source)
        self.entries = entries
        self._rebuild_browser_list()

        total_sites = sum(e.sites for e in entries if e.readable)
        total_folders = sum(e.folders for e in entries if e.readable)
        envs = {(e.source, str(e.profile.profile_dir.parent)) for e in entries
                if e.profile is not None}
        self.set_stat("browsers", str(len(envs)))
        self.set_stat("bookmarks", f"{total_sites:,}")
        self._refresh_backup_count()

        if not entries:
            self.append_log("warn", "未发现任何浏览器书签：本机可能尚未安装浏览器，"
                                    "或都是加密内核（可用“手动添加”指定书签文件）")
            self.set_status("未发现浏览器书签", 0)
            # 空扫描必须清空旧状态，否则界面/下拉框/统计仍指向已不存在的书签源
            self.current = None
            self._load_seq += 1
            self._load_entries.clear()
            self._load_callbacks.clear()
            self._reset_favicon_state()
            self.tree.clear()
            self._tree_nodes.clear()
            self._show_detail(None)
            self.tree_title.setText("书签树")
            self.tree_sub.setText("未发现书签源，可用“手动添加”指定文件")
            self._refresh_combos()
            self._refresh_stats()
            return

        enc = sum(1 for e in entries if e.encrypted)
        bad = sum(1 for e in entries if not e.readable and not e.encrypted)
        self.append_log("success", f"扫描完成：{len(envs)} 个浏览器环境，{len(entries)} 个书签源，"
                                   f"共 {total_sites:,} 条书签、{total_folders} 个文件夹")
        if enc:
            self.append_log("warn", f"其中 {enc} 个书签源为加密/私有格式，"
                                   f"可点选查看提示，或用「工具 → 加密书签诊断」看详情")
        if bad:
            self.append_log("warn", f"其中 {bad} 个书签源读取失败，详见列表提示")
        self.set_status(f"扫描完成：{total_sites:,} 条书签", 0)
        if self.browser_list.count() and self.browser_list.currentRow() < 0:
            self.browser_list.setCurrentRow(0)
        self._refresh_combos()

    # ==================================================================
    # 演示数据（--demo：README / 文档截图用，全程不读取真实书签文件）
    # ==================================================================
    @staticmethod
    def _demo_profile(sub: str) -> SimpleNamespace:
        """伪造 Profile：只为了让列表副标题与路径显示得像真机，不带任何真实路径。"""
        profile_dir = Path("C:/Users/Demo/AppData/Local") / sub / "User Data" / "Default"
        return SimpleNamespace(
            bookmark_file=profile_dir / "Bookmarks",
            profile_dir=profile_dir, profile_name="Default",
            sites=0, folders=0, encrypted=False, readable=True, error="")

    def load_demo(self) -> None:
        """把界面切换为一套合成数据。

        与真实扫描完全隔离——不枚举注册表、不打开任何书签文件，
        因此产出的截图里不可能出现用户的真实书签或路径。
        """
        chrome_tree = demo_tree()
        # 伪造一次校验结果：让状态列有内容，但不发起任何网络请求
        bad = {"https://kaisery.github.io/trpl-zh-cn/",
               "https://www.sqlite.org/docs.html"}
        for site in chrome_tree.iter_sites():
            hit = site.url in bad
            self._check_results[site.url] = validate.CheckResult(
                url=site.url, status="bad" if hit else "ok",
                detail="HTTP 404 · 服务器返回未找到" if hit else "HTTP 200 · 响应正常")

        def make(name: str, color: str, source: str, kind: str, tree: Bookmark,
                 profile, **kw) -> BrowserEntry:
            return BrowserEntry(name=name, color=color, source=source, kind=kind,
                                profile=profile, sites=tree.count_sites(),
                                folders=tree.count_folders(), tree=tree, **kw)

        chrome = make("Google Chrome", "#4285F4", "chrome", "chromium", chrome_tree,
                      self._demo_profile("Google/Chrome"), location="系统盘")
        edge = make("Microsoft Edge", "#0F9D58", "edge", "chromium", _demo_small_tree(12),
                    self._demo_profile("Microsoft/Edge"), location="系统盘")
        firefox = make("Mozilla Firefox", "#FF7139", "firefox", "firefox",
                       _demo_small_tree(9, 4), self._demo_profile("Mozilla/Firefox"),
                       location="系统盘")
        # 加密内核的演示行：展示“只读不可解密”的提示形态
        sogou = BrowserEntry(
            name="搜狗高速浏览器", color="#FF6A00", source="sogou", kind="chromium",
            profile=self._demo_profile("Sogou/SogouExplorer"),
            encrypted=True, readable=False, location="系统盘",
            error="QBCI01 私有格式，当前版本只读不写、无法解密")
        # HTML 文件源：展示“已导入外部 HTML”的形态
        html_file = BrowserEntry(
            name="书签备份.html", color="#8B5CF6", source="html", kind="html",
            html_path=Path("C:/Users/Demo/Desktop/书签备份.html"),
            sites=8, folders=2, readable=True, version="HTML 文件",
            location="桌面", tree=_demo_small_tree(8, 2))

        self.entries = [chrome, edge, firefox, sogou, html_file]
        self.current = chrome

        # 日志：先清掉启动流水，再写一段“典型使用过程”
        self._log_html = []
        self.log_view.clear()
        self.append_log("info", "演示模式：界面数据为合成示例，不读取任何真实书签文件")
        self.append_log("info", "开始扫描：注册表 + 已知目录 + 全部盘符（含非系统盘）")
        total = sum(e.sites for e in self.entries if e.readable)
        self.append_log("success", f"扫描完成：5 个浏览器环境，5 个书签源，"
                                   f"共 {total} 条书签、{sum(e.folders for e in self.entries if e.readable)} 个文件夹")
        self._rebuild_browser_list()      # 选中第 0 行 → 走正常载入流程（日志里出现“已载入”）
        self.append_log("info", "开始校验链接（并发 8）…")
        self.append_log("success", "校验完成：正常 15 条、失效 2 条")
        self.append_log("warn", "2 条链接失效，已归入「失效归档」，可按 TSV 导出清单")

        self._refresh_combos()
        self.set_stat("browsers", str(len({e.source for e in self.entries})))
        self._refresh_stats()
        self.set_stat("backups", "12")
        self.set_status(f"已载入 {chrome.name}：{chrome.sites} 条书签", 0)

        # 目标默认选 Edge（源与目标不同，“导入到目标浏览器”才是可用状态）
        for i in range(self.dst_combo.count()):
            if self.dst_combo.itemData(i) is edge:
                self.dst_combo.setCurrentIndex(i)
                break
        # 选中树里第一条书签（深度优先，即“开发 / GitHub”），让右侧详情有内容
        stack = [self.tree.topLevelItem(i)
                 for i in reversed(range(self.tree.topLevelItemCount()))]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            node = self._tree_nodes.get(id(item))
            if node is not None and not node.is_folder:
                self.tree.setCurrentItem(item)
                self.tree.scrollToTop()
                break
            stack.extend(item.child(i) for i in reversed(range(item.childCount())))

    def _rebuild_browser_list(self) -> None:
        current_key = self.current.key if self.current else None
        self.browser_list.blockSignals(True)
        self.browser_list.clear()
        self._browser_rows = []
        for entry in self.entries:
            item = QListWidgetItem()
            row = BrowserRow(entry)
            self._browser_rows.append(row)
            item.setSizeHint(QSize(0, 58))
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.browser_list.addItem(item)
            self.browser_list.setItemWidget(item, row)
        self.browser_list.blockSignals(False)
        if current_key is not None:
            for i, entry in enumerate(self.entries):
                if entry.key == current_key:
                    self.browser_list.setCurrentRow(i)
                    break

    def _refresh_combos(self) -> None:
        src_entry = self.src_combo.currentData()
        dst_entry = self.dst_combo.currentData()
        self.src_combo.blockSignals(True)
        self.dst_combo.blockSignals(True)
        self.src_combo.clear()
        self.dst_combo.clear()
        for entry in self.entries:
            label = f"{entry.name}（{entry.sites} 条）"
            self.src_combo.addItem(label, entry)
            if not entry.is_file_source and entry.readable and not entry.encrypted:
                self.dst_combo.addItem(label, entry)
        for combo, keep in ((self.src_combo, src_entry), (self.dst_combo, dst_entry)):
            if keep is not None:
                keep_key = keep.key
                for i in range(combo.count()):
                    item = combo.itemData(i)
                    if item is not None and item.key == keep_key:
                        combo.setCurrentIndex(i)
                        break
        self.src_combo.blockSignals(False)
        self.dst_combo.blockSignals(False)
        self._refresh_transfer_hint()

    def _entry_by_name(self, name: str) -> BrowserEntry | None:
        return next((e for e in self.entries if e.name == name), None)

    def _current_pair(self) -> tuple[BrowserEntry | None, BrowserEntry | None]:
        return self.src_combo.currentData(), self.dst_combo.currentData()

    @staticmethod
    def _same_source(src: BrowserEntry | None, dst: BrowserEntry | None) -> bool:
        """按真实文件路径判断同源，避免重复添加同一书签文件时绕过覆盖检查。"""
        if src is None or dst is None:
            return False
        if src is dst:
            return True
        left, right = src.path, dst.path
        if not left or not right:
            return False
        try:
            left_key = str(Path(left).resolve(strict=False)).casefold()
            right_key = str(Path(right).resolve(strict=False)).casefold()
            return left_key == right_key
        except OSError:
            return left.casefold() == right.casefold()

    def _set_transfer_buttons(self, import_ok: bool, clear_ok: bool) -> None:
        if hasattr(self, "import_btn"):
            self.import_btn.setEnabled(import_ok)
            self.import_btn.setToolTip(
                "按所选模式把源书签导入目标浏览器（点击后二次确认）" if import_ok
                else "需要：一个已载入的源（不等于目标）+ 一个可写的目标浏览器")
            self.clear_btn.setEnabled(clear_ok)
            self.clear_btn.setToolTip(
                "清空目标浏览器全部书签（二次确认 + 自动备份）" if clear_ok
                else "目标浏览器不可写（未读取成功或为加密内核）")

    def _refresh_transfer_hint(self) -> None:
        src, dst = self._current_pair()
        if src is None:
            self.src_info.setText("请先扫描或手动添加书签源")
            self.src_info.setToolTip("")
        else:
            self.src_info.setText(f"待导入 {src.sites} 条 · {src.path}")
            self.src_info.setToolTip(src.path)
        if dst is None:
            self.dst_info.setText("请选择目标浏览器")
            self._set_transfer_buttons(False, False)
            return
        self.dst_info.setToolTip(dst.path)
        same = self._same_source(src, dst)
        if src is None:
            self.dst_info.setText("请选择源浏览器")
            self.style(self.dst_info, f"color: {C.TEXT_MUTED}; font-size: 11px;")
        elif same:
            self.dst_info.setText("⚠ 源与目标不能相同：可先把一个 HTML 书签文件作为源")
            self.style(self.dst_info, f"color: {C.ERR}; font-size: 11px;")
        else:
            loaded = "已载入" if dst.tree is not None else "未载入，追加导入时会自动读取"
            self.dst_info.setText(f"目标现有 {dst.sites} 条（{dst.location} · {loaded}）")
            self.style(self.dst_info, f"color: {C.TEXT_MUTED}; font-size: 11px;")
        usable = (src is not None and not same and src.tree is not None
                  and dst.readable and not dst.encrypted)
        self._set_transfer_buttons(usable, dst.readable and not dst.encrypted)

    # ==================================================================
    # 选择书签源 / 读取书签
    # ==================================================================
    def _on_browser_changed(self, cur: QListWidgetItem, _prev) -> None:
        if cur is None:
            return
        entry = cur.data(Qt.ItemDataRole.UserRole)
        if self._checking and self.current is not None and entry is not self.current:
            # 校验期间禁止切换：把选中行恢复到当前浏览器
            self.browser_list.blockSignals(True)
            for i in range(self.browser_list.count()):
                item = self.browser_list.item(i)
                if item.data(Qt.ItemDataRole.UserRole) is self.current:
                    self.browser_list.setCurrentRow(i)
                    break
            self.browser_list.blockSignals(False)
            self.append_log("warn", "校验进行中，完成前无法切换浏览器")
            return
        self.current = entry
        self.tree_title.setText(f"书签树 · {entry.name}")
        self.lock_badge.setVisible(bool(entry.encrypted))
        self.tree_sub.setText(f"{entry.sites} 条书签 · {entry.folders} 个文件夹")
        self._refresh_folder_combo()
        if entry.encrypted and not entry.readable:
            self.append_log("warn", f"{entry.name} 的书签为加密存储且未能自动解密；"
                                    f"可用「工具 → 加密书签诊断」查看原因并反馈")
        if entry.tree is not None:
            self._fill_tree()
            self.append_log("info", f"已载入 {entry.name}：{entry.tree.count_sites()} 条书签")
            return
        self.start_load(entry)

    def start_load(self, entry: BrowserEntry, on_done=None) -> None:
        self._load_seq += 1
        token = self._load_seq
        self._load_entries[token] = entry
        if on_done is not None:
            self._load_callbacks[token] = on_done
        if on_done is None:
            # 只清空树还不够：上一批 favicon 回调仍持有已删除的 item，会触发崩溃。
            self.tree.clear()
            self._tree_nodes.clear()
            self._reset_favicon_state()
            self.set_status(f"正在读取 {entry.name}…", 20)
        if entry.encrypted:
            self.append_log("info", f"{entry.name} 的书签为加密存储，正在自动尝试解密…")
        self.progress.setRange(0, 0)

        def work() -> None:
            try:
                if entry.html_path is not None:
                    tree, _ = html_io.import_html(entry.html_path)
                else:
                    tree = browsers.read_profile(entry.profile)
                self.load_done.emit(token, tree, "")
            except Exception as exc:  # noqa: BLE001
                self.load_done.emit(token, None, f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _on_load_done(self, token: int, tree, error: str) -> None:
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        entry = self._load_entries.pop(token, None)
        callback = self._load_callbacks.pop(token, None)
        if entry is None:
            return
        # 普通选择载入：token 过期就丢弃；带回调的载入（追加导入）是用户显式请求，
        # 即使期间切换了浏览器也要完成目标读取，但只回写目标 entry，不碰当前树。
        if callback is None and token != self._load_seq:
            return
        if error or tree is None:
            entry.readable = False
            entry.error = error
            if callback is not None:
                callback(None, error)
                return
            if entry is not self.current:
                return
            self.append_log("error", f"读取 {entry.name} 失败：{error}")
            self.set_status("读取失败", 0)
            self.tree_sub.setText(f"读取失败：{error}")
            return
        entry.tree = tree
        entry.sites = tree.count_sites()
        entry.folders = tree.count_folders()
        entry.dirty = False
        entry.readable = True
        if callback is not None:
            callback(entry, "")
        if entry is not self.current:
            return
        self._fill_tree()
        self.tree_sub.setText(f"{entry.sites} 条书签 · {entry.folders} 个文件夹")
        self._refresh_folder_combo()
        self.set_status(f"已载入 {entry.name}：{entry.sites} 条书签", 0)
        self.append_log("success", f"已载入 {entry.name}：{entry.sites} 条书签、"
                                   f"{entry.folders} 个文件夹")
        if entry.encrypted:
            # 注意：写入入口对 encrypted 源一律拒绝（见 import_to_target /
            # write_current），这里不能再承诺“会按原加密方式回写”。
            self.append_log("info", "该浏览器的加密书签已自动解密读取；"
                                    "为避免写坏原文件，本版本对该内核只读不写"
                                    "（可导出为 HTML 后再导入其他浏览器）")
        self._refresh_stats()
        self._refresh_transfer_hint()

    def _refresh_stats(self) -> None:
        readable = [e for e in self.entries if e.readable and e.tree is not None]
        self.set_stat("bookmarks", f"{sum(e.sites for e in readable):,}")

    def _refresh_backup_count(self) -> None:
        count = len(list(self.backup_dir.glob("*.bak"))) if self.backup_dir.exists() else 0
        self.set_stat("backups", str(count))

    MAX_BACKUPS = 200

    def _prune_backups(self, keep: int = MAX_BACKUPS) -> None:
        """只保留最近 keep 份备份（含 -wal/-shm 附属文件）。

        每次导入 / 清空 / 写入都会自动备份，长期使用会无限堆积；超出部分按
        修改时间从旧到新删除。
        """
        if not self.backup_dir.exists():
            return
        try:
            files = sorted(self.backup_dir.glob("*.bak"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return
        for old in files[keep:]:
            for suffix in ("", "-wal", "-shm"):
                try:
                    Path(str(old) + suffix).unlink()
                except OSError:
                    pass
        if self.backup_dir.exists():
            self._refresh_backup_count()

    # ==================================================================
    # 书签树
    # ==================================================================
    def _refresh_entry_counts(self, entry: BrowserEntry | None = None) -> None:
        """书签树被修改后，重算该源的书签/文件夹数并同步各处显示。

        修改 entry.tree 后如果只重绘书签树，左侧列表的“N 条”徽标、下拉框里的
        “（N 条）”以及树标题下方的统计仍是旧值；本方法统一刷新它们。
        """
        entry = entry or self.current
        if entry is None or entry.tree is None:
            return
        entry.sites = entry.tree.count_sites()
        entry.folders = entry.tree.count_folders()
        entry.dirty = True              # 标记“有未写回的修改”，重新扫描前会提示
        self.tree_sub.setText(f"{entry.sites} 条书签 · {entry.folders} 个文件夹")
        # 重建左侧列表（按 name 恢复当前选中，内部 blockSignals 不会触发切换）
        self._rebuild_browser_list()
        self._refresh_combos()
        self._refresh_stats()

    def _reset_favicon_state(self) -> None:
        """清空所有 favicon 相关状态；树被重绘/清空前必须调用。"""
        self.favicon_loader.stop()
        self.favicon_loader.reset([])          # 新建 stop 事件并清空队列
        self._favicon_timer.stop()
        self._favicon_items.clear()
        self._favicon_pending.clear()

    def _fill_tree(self) -> None:
        """按当前书签源重绘书签树。"""
        self.tree.clear()
        self._tree_nodes.clear()
        # 停止上一轮 favicon 任务并清空映射：旧结果到达时会因 key 不存在被丢弃
        self._reset_favicon_state()
        pal = TH.tokens()
        folder_ic = folder_icon("#f0b429" if not pal.dark else "#e0a92e")
        site_ic = site_icon(pal.LINK)
        self._favicon_placeholder = site_ic
        entry = self.current
        if entry is None or entry.tree is None:
            return

        def add(parent_item, node: Bookmark) -> None:
            if node.is_folder:
                item = QTreeWidgetItem([node.name, "", fmt_time(node.date_added), ""])
                font = item.font(0)
                font.setBold(True)
                item.setFont(0, font)
                item.setForeground(0, QColor(pal.TEXT))
                item.setIcon(0, folder_ic)
                if parent_item is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent_item.addChild(item)
                self._tree_nodes[id(item)] = node
                for child in node.children:
                    add(item, child)
            else:
                result = self._check_results.get(node.url)
                item = QTreeWidgetItem([node.name, node.url, fmt_time(node.date_added),
                                        result.label if result else ""])
                item.setForeground(1, QColor(pal.LINK))
                item.setForeground(2, QColor(pal.TEXT_MUTED))
                item.setIcon(0, site_ic)          # 先显示统一占位图标
                item.setToolTip(1, node.url)
                # 登记异步 favicon 任务（自增 key，重建树后旧结果不会串位）
                key = self._favicon_seq
                self._favicon_seq += 1
                self._favicon_items[key] = item
                self._favicon_pending[id(item)] = (key, node.url)
                if result is not None:
                    color = self._result_color(result.status)
                    item.setForeground(3, QColor(color))
                    item.setToolTip(3, result.detail)
                    item.setIcon(3, status_icon(color))
                if parent_item is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent_item.addChild(item)
                self._tree_nodes[id(item)] = node

        for child in entry.tree.children:
            add(None, child)
        self.tree.expandAll()
        self._apply_filters()
        # 树构建完成后再启动后台加载：折叠/展开与图标加载互不阻塞。
        # BOOKMARK_NO_FAVICON=1 用于测试/离线场景，跳过后台网络请求。
        if not os.environ.get("BOOKMARK_NO_FAVICON"):
            self._schedule_visible_favicons()
            self._favicon_timer.start()        # 布局完成后补抓一次

    def _schedule_visible_favicons(self) -> None:
        """只登记当前视口内书签的图标任务（懒加载）。

        5000 条书签若一次性排队，光图标就要抓几分钟；这里按行扫描视口，
        滚动/展开时再由防抖定时器补抓，用户看到的图标优先到位。
        """
        if os.environ.get("BOOKMARK_NO_FAVICON") or not self._favicon_pending:
            return
        viewport = self.tree.viewport()
        height = viewport.height() if viewport is not None else 0
        if height <= 0:
            return
        step = max(6, self.tree.sizeHintForRow(0) // 2 or 8)
        jobs: list[tuple[int, str]] = []
        y = 0
        while y < height:
            item = self.tree.itemAt(1, y)
            if item is not None:
                job = self._favicon_pending.pop(id(item), None)
                if job is not None:
                    jobs.append(job)
            y += step
        if jobs:
            self.favicon_loader.enqueue(jobs)

    def _on_favicon_ready(self, key: int, data: object) -> None:
        """后台 favicon 就绪：在主线程换成真实图标；失败/超时保持统一占位图标。"""
        item = self._favicon_items.pop(key, None)
        if item is None:                      # 树已重建，旧任务结果直接丢弃
            return
        try:
            if isinstance(data, (bytes, bytearray)) and data:
                pix = QPixmap()
                if pix.loadFromData(bytes(data)) and not pix.isNull():
                    item.setIcon(0, QIcon(pix.scaled(
                        16, 16, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)))
                    return
            item.setIcon(0, self._favicon_placeholder)
        except RuntimeError:
            # 极端竞态下 item 的 C++ 对象已被 tree.clear() 删除；忽略迟到结果。
            return

    def _result_color(self, status: str) -> str:
        pal = TH.tokens()
        return {"ok": pal.OK, "bad": pal.ERR, "warn": pal.WARN,
                "skip": pal.TEXT_MUTED}.get(status, pal.TEXT_MUTED)

    def _refresh_folder_combo(self) -> None:
        self.ed_folder.clear()
        entry = self.current
        if entry is None or entry.tree is None:
            return

        def walk(node: Bookmark, path: str) -> None:
            for child in node.children:
                if child.is_folder:
                    full = f"{path} / {child.name}" if path else child.name
                    self.ed_folder.addItem(full)
                    walk(child, full)

        self.ed_folder.addItem("（根目录 / 书签栏）")
        walk(entry.tree, "")

    def _selected_nodes(self) -> list[tuple[QTreeWidgetItem, Bookmark]]:
        return [(item, self._tree_nodes[id(item)]) for item in self.tree.selectedItems()
                if id(item) in self._tree_nodes]

    def _on_tree_selection(self) -> None:
        picked = self._selected_nodes()
        if not picked:
            self.sel_label.setText("未选中条目")
            self._show_detail(None)
            return
        self.sel_label.setText(f"已选中 {len(picked)} 项")
        self._show_detail(picked[0][1])

    def _show_detail(self, node: Bookmark | None) -> None:
        if node is None:
            self.ed_name.setText("")
            self.ed_url.setText("")
            self.ed_time.setText("")
            self.valid_badge.setText("—")
            self.valid_badge.setObjectName("Badge")
            self._restyle(self.valid_badge)
            self.dt_hint.setText("在上方书签树中选择一条书签")
            return
        self.dt_hint.setText("文件夹：可整体导出，或作为添加书签的位置" if node.is_folder
                             else "双击可在浏览器中打开该网址")
        self.ed_name.setText(node.name)
        self.ed_url.setText(node.url)
        self.ed_time.setText(fmt_time(node.date_added))
        self.btn_open.setEnabled(not node.is_folder)
        self.ed_url.setEnabled(self.btn_edit.isChecked() and not node.is_folder)
        result = self._check_results.get(node.url)
        if node.is_folder:
            self.valid_badge.setText("文件夹")
            self.valid_badge.setObjectName("Badge")
            self.valid_badge.setToolTip("")
        elif result is None:
            self.valid_badge.setText("未校验")
            self.valid_badge.setObjectName("Badge")
            self.valid_badge.setToolTip("点击“校验此链接”检测是否可访问")
        else:
            self.valid_badge.setText(result.label)
            self.valid_badge.setObjectName(
                {"ok": "BadgeOk", "bad": "BadgeWarn", "warn": "BadgeWarn"}.get(
                    result.status, "Badge"))
            self.valid_badge.setToolTip(result.detail)
        self._restyle(self.valid_badge)

    def _restyle(self, widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _on_search(self, _text: str) -> None:
        self._apply_filters()

    def _on_status_filter(self, mode: str) -> None:
        """切换书签状态过滤（全部 / 有效 / 存疑 / 失效），立即刷新树。"""
        self.status_filter = mode
        idx = self.status_filter_combo.findData(mode)
        if idx >= 0 and self.status_filter_combo.currentIndex() != idx:
            self.status_filter_combo.blockSignals(True)
            self.status_filter_combo.setCurrentIndex(idx)
            self.status_filter_combo.blockSignals(False)
        self._apply_filters()
        label = {"all": "全部", "ok": "有效", "warn": "存疑", "bad": "失效"}.get(mode, mode)
        self.append_log("info", f"书签过滤：{label}")

    def _on_status_filter_combo(self, _index: int) -> None:
        mode = self.status_filter_combo.currentData() or "all"
        self._on_status_filter(mode)

    def _apply_filters(self) -> None:
        """按“搜索关键词 + 状态过滤”联合决定每个树项的显隐。"""
        text = self.search.text().strip().lower()
        mode = getattr(self, "status_filter", "all")

        def status_hit(node: Bookmark) -> bool:
            if mode == "all":
                return True
            res = self._check_results.get(node.url)
            return bool(res and res.status == mode)

        def walk(item: QTreeWidgetItem) -> bool:
            node = self._tree_nodes.get(id(item))
            text_hit = (not text) or text in item.text(0).lower() or text in item.text(1).lower()
            if node is not None and node.is_folder:
                child_hit = False
                for i in range(item.childCount()):
                    if walk(item.child(i)):
                        child_hit = True
                visible = child_hit or (text_hit and mode == "all")
            else:
                visible = bool(node is not None and text_hit and status_hit(node))
            item.setHidden(not visible)
            return visible

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            walk(root.child(i))

    def _global_search(self, query: str = "", folder_filter: str = "",
                       days: int = 0) -> list[dict[str, str]]:
        """跨所有已载入书签源搜索；按名称/网址/文件夹路径/加入时间筛选。"""
        needle = (query or "").strip().lower()
        folder_needle = (folder_filter or "").strip().lower()
        cutoff = int(time.time()) - int(days) * 86400 if days else 0
        rows: list[dict[str, str]] = []
        for entry in self.entries:
            if entry.tree is None:
                continue
            stack = [(child, "") for child in reversed(entry.tree.children)]
            while stack:
                node, prefix = stack.pop()
                if node.is_folder:
                    path = f"{prefix}/{node.name}".strip("/")
                    stack.extend((child, path) for child in reversed(node.children))
                    continue
                if not node.url:
                    continue
                if needle and needle not in node.name.lower() and needle not in node.url.lower():
                    continue
                if folder_needle and folder_needle not in prefix.lower():
                    continue
                if cutoff and node.date_added < cutoff:
                    continue
                rows.append({
                    "source": entry.name,
                    "name": node.name,
                    "url": node.url,
                    "folder": prefix,
                    "date": fmt_time(node.date_added),
                })
        return rows

    def open_global_search(self) -> None:
        DLG.GlobalSearchDialog(self._global_search, self).exec()

    def _on_tree_double_click(self, item: QTreeWidgetItem, _column: int) -> None:
        node = self._tree_nodes.get(id(item))
        if node is not None and not node.is_folder:
            self.open_selected()
        elif item is not None:
            item.setExpanded(not item.isExpanded())

    def _tree_menu(self, pos: QPoint) -> None:
        from PyQt6.QtWidgets import QMenu

        item = self.tree.itemAt(pos)
        # 右键未选中的行时，先把它设为当前选中，避免操作到其它已选条目
        if item is not None and not item.isSelected():
            self.tree.clearSelection()
            item.setSelected(True)
            self.tree.setCurrentItem(item)
        node = self._tree_nodes.get(id(item)) if item is not None else None
        menu = QMenu(self)
        if node is not None and not node.is_folder:
            entries = [
                ("在浏览器中打开", "Ctrl+Enter", self.open_selected),
                ("复制网址", "Ctrl+C", self.copy_selected_url),
                ("校验该链接", "检测是否可访问", self.validate_selected),
                ("编辑…", "F2", self.edit_bookmark),
                ("移动到文件夹…", "把选中书签移动到其他文件夹",
                 self.move_selected_to_folder),
                ("删除", "Delete", self.delete_bookmarks),
            ]
        else:
            entries = [
                ("在此处添加书签…", "Ctrl+N", self.add_bookmark),
                ("编辑文件夹…", "F2", self.edit_bookmark),
                ("移动到文件夹…", "把选中文件夹移动到其他文件夹",
                 self.move_selected_to_folder),
                ("删除", "Delete", self.delete_bookmarks),
                ("展开 / 折叠", "", self._toggle_expand),
            ]
        for text, tip, slot in entries:
            action = QAction(f"{text}    {tip}" if tip else text, self)
            action.triggered.connect(slot)
            menu.addAction(action)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _toggle_expand(self) -> None:
        for item in self.tree.selectedItems():
            item.setExpanded(not item.isExpanded())

    # ==================================================================
    # 编辑
    # ==================================================================
    def _toggle_edit(self, on: bool) -> None:
        self.btn_edit.setText("取消编辑" if on else "启用编辑")
        picked = self._selected_nodes()
        is_folder = bool(picked) and picked[0][1].is_folder
        self.ed_name.setEnabled(on)
        self.ed_url.setEnabled(on and not is_folder)
        self.ed_folder.setEnabled(on)
        self.btn_save.setEnabled(on)
        if on:
            self.append_log("info", "已进入编辑状态：改完后点“保存修改”，"
                                    "再用“文件 → 写入浏览器”写回文件")

    def _parent_of(self, node: Bookmark) -> Bookmark | None:
        entry = self.current
        if entry is None or entry.tree is None:
            return None

        def walk(cur: Bookmark) -> Bookmark | None:
            for child in cur.children:
                if child is node:
                    return cur
                hit = walk(child)
                if hit is not None:
                    return hit
            return None

        return walk(entry.tree)

    def _is_ancestor(self, ancestor: Bookmark, node: Bookmark) -> bool:
        """ancestor 是否为 node 本身或其后代。"""
        if ancestor is node:
            return True
        return any(self._is_ancestor(c, node) for c in ancestor.children)

    def _move_nodes_to(self, nodes: list[Bookmark], target: Bookmark) -> int:
        """把 nodes 移到 target（仅操作内存），返回实际移动的条目数。"""
        entry = self.current
        if entry is None or entry.tree is None:
            return 0
        root = entry.tree

        # 去重；若同时选中了文件夹和它的子孙，只移动文件夹本身
        unique: list[Bookmark] = []
        seen: set[int] = set()
        for n in nodes:
            if id(n) not in seen:
                seen.add(id(n))
                unique.append(n)
        moving = [n for n in unique
                  if not any(m is not n and m.is_folder and self._is_ancestor(m, n)
                             for m in unique)]

        moved = 0
        for node in moving:
            if node is root:
                continue
            if node.is_folder and self._is_ancestor(node, target):
                continue                      # 不能移动到自身或自己的子孙
            parent = self._parent_of(node)
            if parent is None or parent is target:
                continue                      # 已在目标文件夹中
            try:
                parent.children.remove(node)
            except ValueError:
                continue
            target.children.append(node)
            moved += 1
        return moved

    def _select_nodes(self, nodes: list[Bookmark]) -> None:
        """在重建后的树中恢复这些节点的多选状态。"""
        wanted = {id(n) for n in nodes}
        matched: list[QTreeWidgetItem] = []

        def walk(item: QTreeWidgetItem) -> None:
            node = self._tree_nodes.get(id(item))
            if node is not None and id(node) in wanted:
                matched.append(item)
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        if not matched:
            return
        self.tree.clearSelection()
        # 先设当前项，再逐个选中；避免 setCurrentItem 覆盖多选
        self.tree.setCurrentItem(matched[0])
        for item in matched:
            item.setSelected(True)
        self.tree.scrollToItem(matched[0])

    def move_selected_to_folder(self) -> None:
        """把选中的书签 / 文件夹批量移动到指定文件夹。"""
        entry = self.current
        if entry is None or entry.tree is None:
            self.append_log("warn", "请先选择一个已读取的书签源")
            return
        picked = self._selected_nodes()
        if not picked:
            self.append_log("warn", "请先在书签树中选择要移动的书签")
            return
        nodes = [n for _i, n in picked]
        dlg = DLG.MoveToFolderDialog(entry.tree, nodes, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        target = dlg.target()
        if target is None:
            target = entry.tree
        moved = self._move_nodes_to(nodes, target)
        if moved == 0:
            self.append_log("warn", "没有条目需要移动（已在目标文件夹中或目标无效）")
            return
        # 移动后仍在目标文件夹中的节点（含原本就在目标中的）恢复选中
        moved_nodes = [n for n in nodes if self._parent_of(n) is target]
        self._fill_tree()
        self._select_nodes(moved_nodes)
        self._refresh_entry_counts(entry)
        target_name = "根目录 / 书签栏" if target is entry.tree else target.name
        self.append_log("success", f"已移动 {moved} 个条目到「{target_name}」")
        self.set_status("移动已应用到内存，写回浏览器请用“文件 → 写入浏览器”", 0)

    def _target_folder(self, path_text: str) -> Bookmark | None:
        entry = self.current
        if entry is None or entry.tree is None:
            return None
        if path_text.startswith("（根目录"):
            return entry.tree
        node = entry.tree
        for name in [p.strip() for p in path_text.split(" / ") if p.strip()]:
            nxt = next((c for c in node.children if c.is_folder and c.name == name), None)
            if nxt is None:
                return None
            node = nxt
        return node

    def save_detail(self) -> None:
        picked = self._selected_nodes()
        if not picked:
            self.append_log("warn", "请先在书签树中选择要修改的条目")
            return
        _item, node = picked[0]
        name = self.ed_name.text().strip()
        url = self.ed_url.text().strip()
        if not name:
            QMessageBox.warning(self, "无法保存", "名称不能为空")
            return
        if not node.is_folder:
            if not validate.valid_bookmark_url(url):
                # 与“添加书签”对话框共用同一套白名单，避免两个入口口径不一致。
                QMessageBox.warning(self, "无法保存",
                                    f"“{url}”不是有效的网址。\n"
                                    "请以 http:// 或 https:// 开头（也支持 ftp/file/mailto 等）。")
                return
        old_parent = self._parent_of(node)
        new_folder = self._target_folder(self.ed_folder.currentText())
        # 防环：文件夹不能移动到自身或其子孙里，否则整棵子树会与根断开
        if (new_folder is not None and old_parent is not None
                and new_folder is not old_parent and node.is_folder
                and self._is_ancestor(node, new_folder)):
            QMessageBox.warning(self, "无法保存",
                                "不能把文件夹移动到它自己或其子文件夹中。")
            return
        node.name = name
        if not node.is_folder:
            node.url = url
        moved = False
        if new_folder is not None and old_parent is not None and new_folder is not old_parent:
            try:
                old_parent.children.remove(node)
                new_folder.children.append(node)
                moved = True
            except ValueError:
                pass
        self._fill_tree()
        self._refresh_entry_counts()
        self.append_log("success", f"已修改书签：{name}"
                                   + ("（并移动到新文件夹）" if moved else ""))
        self.set_status("修改已应用到内存，写回浏览器请用“文件 → 写入浏览器”", 0)

    def add_bookmark(self) -> None:
        entry = self.current
        if entry is None or entry.tree is None:
            self.append_log("warn", "请先选择一个已读取的书签源")
            return
        picked = self._selected_nodes()
        parent = entry.tree
        if picked:
            node = picked[0][1]
            parent = node if node.is_folder else (self._parent_of(node) or entry.tree)
        dlg = DLG.AddBookmarkDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        url = dlg.bookmark_url()
        if not validate.valid_bookmark_url(url):
            # 对话框已校验一次，这里再做防御性检查，避免绕过对话框的调用路径。
            QMessageBox.warning(self, "无法添加", f"“{url}”不是有效的网址。")
            return
        node = Bookmark(name=dlg.bookmark_name(), url=url, source=entry.source)
        parent.children.append(node)
        self._fill_tree()
        self._refresh_entry_counts()
        self.append_log("success", f"已添加书签：{node.name} → {node.url}"
                                   f"（位置：{parent.name}）")
        self.set_status("新书签已加入内存，写回浏览器请用“文件 → 写入浏览器”", 0)

    def edit_bookmark(self) -> None:
        if not self.tree.selectedItems():
            self.append_log("warn", "请先在书签树中选择要编辑的条目")
            return
        if not self.btn_edit.isChecked():
            self.btn_edit.setChecked(True)
        self.ed_name.setFocus()
        self.ed_name.selectAll()

    def delete_bookmarks(self) -> None:
        picked = self._selected_nodes()
        if not picked:
            self.append_log("warn", "请先在书签树中选择要删除的条目")
            return
        sites = sum(n.count_sites() for _i, n in picked)
        folders = sum(n.count_folders() for _i, n in picked)
        names = "、".join(n.name for _i, n in picked[:3]) + ("…" if len(picked) > 3 else "")
        dlg = DLG.ConfirmDialog(
            "确认删除书签",
            [f"即将删除 {len(picked)} 个条目：{names}",
             f"其中包含 {sites} 条书签、{folders} 个文件夹。",
             "删除只影响内存中的书签树；用“文件 → 写入浏览器”写回文件前会自动备份。"],
            keyword="删除", parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self.append_log("info", "已取消删除")
            return
        for _item, node in picked:
            parent = self._parent_of(node)
            if parent is not None:
                try:
                    parent.children.remove(node)
                except ValueError:
                    pass
        self._fill_tree()
        self._refresh_entry_counts()
        self.append_log("success", f"已删除 {len(picked)} 个条目（{sites} 条书签）")

    def copy_selected_url(self) -> None:
        picked = self._selected_nodes()
        urls = [n.url for _i, n in picked if n.url]
        if not urls:
            return
        QApplication.clipboard().setText("\n".join(urls))
        self.append_log("info", f"已复制 {len(urls)} 个网址到剪贴板")

    def open_selected(self) -> None:
        picked = self._selected_nodes()
        if not picked:
            return
        node = picked[0][1]
        if node.is_folder:
            return
        entry = self.current
        key = entry.source if entry is not None else ""
        if browsers.open_url(node.url, key):
            self.append_log("info", f"已用浏览器打开：{node.url}")
        else:
            self.append_log("error", f"打开失败（未找到可用的浏览器）：{node.url}")

    # ==================================================================
    # 校验
    # ==================================================================
    def _checking_urls(self) -> list[str]:
        picked = self._selected_nodes()
        if picked:
            return [n.url for _i, n in picked if n.url]
        entry = self.current
        if entry is None or entry.tree is None:
            return []
        return [s.url for s in entry.tree.iter_sites() if s.url]

    def validate_selected(self) -> None:
        self._start_check(self._checking_urls())

    def validate_all(self) -> None:
        entry = self.current
        if entry is None or entry.tree is None:
            self.append_log("warn", "请先选择一个已读取的书签源")
            return
        self._start_check([s.url for s in entry.tree.iter_sites() if s.url])

    def _start_check(self, urls: list[str]) -> None:
        if self._checking:
            # 再次按 F6 / 点同名菜单项即请求取消；底层线程池会撤销尚未开始的任务。
            if self._check_stop is not None:
                self._check_stop.set()
            self.append_log("warn", "已请求取消校验，正在收尾…")
            return
        urls = [u for u in dict.fromkeys(urls) if u]
        if not urls:
            self.append_log("warn", "没有可校验的链接")
            return
        self._checking = True
        self._check_stop = threading.Event()
        self._set_browser_lock(True)
        self.set_status(f"正在校验 {len(urls)} 个链接…（再次按 F6 可取消）", 0)
        self.progress.setValue(0)
        self.append_log("info", f"开始校验 {len(urls)} 个链接"
                                f"（并发 {validate.DEFAULT_WORKERS} 路，超时 {validate.TIMEOUT} 秒）")
        self.append_log("info", "校验期间已锁定浏览器选择，再次按 F6 可取消")

        def progress(done: int, total: int) -> None:
            self.check_progress.emit(done, total)

        stop_event = self._check_stop

        def work() -> None:
            try:
                results = validate.check_many(
                    urls, workers=validate.DEFAULT_WORKERS, progress=progress,
                    should_stop=lambda: stop_event.is_set())
            except Exception as exc:  # noqa: BLE001
                self.log_signal.emit("error", f"校验失败：{type(exc).__name__}: {exc}")
                results = None
            self.check_done.emit(results)

        threading.Thread(target=work, daemon=True).start()

    def _on_check_progress(self, done: int, total: int) -> None:
        percent = int(done * 100 / max(total, 1))
        self.progress.setValue(percent)
        self.set_status(f"校验中… {done}/{total}（再次按 F6 可取消）", percent)

    def _set_browser_lock(self, locked: bool) -> None:
        """校验期间锁定浏览器选择控件与会改变条目的菜单入口；结束后恢复。"""
        locked_actions = ("import_html", "write", "add", "edit", "delete",
                          "scan", "manual_add", "clear", "archive_bad",
                          "export_bad", "recheck_bad")
        actions = {name: self._menu_actions[name] for name in locked_actions
                   if name in self._menu_actions}
        if locked:
            if self._check_lock is None:
                self._check_lock = {
                    "list": self.browser_list.isEnabled(),
                    "src": self.src_combo.isEnabled(),
                    "dst": self.dst_combo.isEnabled(),
                    "scan": self.scan_btn.isEnabled(),
                    "actions": {name: action.isEnabled()
                                for name, action in actions.items()},
                }
            self.browser_list.setEnabled(False)
            self.src_combo.setEnabled(False)
            self.dst_combo.setEnabled(False)
            self.scan_btn.setEnabled(False)
            for action in actions.values():
                action.setEnabled(False)
            self.browser_list.setToolTip("正在校验链接，完成前无法切换浏览器")
            self.tree_sub.setText("正在校验链接… 完成前无法切换浏览器")
        else:
            state = self._check_lock or {}
            action_state = state.get("actions", {})
            self.browser_list.setEnabled(bool(state.get("list", True)))
            self.src_combo.setEnabled(bool(state.get("src", True)))
            self.dst_combo.setEnabled(bool(state.get("dst", True)))
            self.scan_btn.setEnabled(bool(state.get("scan", True)))
            for name, action in actions.items():
                action.setEnabled(bool(action_state.get(name, True)))
            self._check_lock = None
            self.browser_list.setToolTip("")
            if self.current is not None:
                self.tree_sub.setText(
                    f"{self.current.sites} 条书签 · {self.current.folders} 个文件夹")
            else:
                self.tree_sub.setText("选择左侧浏览器查看书签")

    def _on_check_done(self, results) -> None:
        self._checking = False
        try:
            self.progress.setValue(0)
            if results is None:
                self.set_status("校验失败，浏览器选择已恢复", 0)
                self.append_log("error", "校验失败")
                return
            self._check_results.update(results)
            counts: dict[str, int] = {}
            for res in results.values():
                counts[res.status] = counts.get(res.status, 0) + 1
            picked = self._selected_nodes()
            self._fill_tree()
            self._show_detail(picked[0][1] if picked else None)
            self.set_status(f"校验完成：有效 {counts.get('ok', 0)}，"
                            f"失效 {counts.get('bad', 0)}，存疑 {counts.get('warn', 0)}", 0)
            self.append_log("success", f"校验完成：有效 {counts.get('ok', 0)} 条，"
                                       f"失效 {counts.get('bad', 0)} 条，"
                                       f"存疑 {counts.get('warn', 0)} 条")
            bad = [r.url for r in results.values() if r.status == "bad"]
            for url in bad[:5]:
                self.append_log("error", f"  失效链接：{url}")
            if len(bad) > 5:
                self.append_log("error", f"  …另有 {len(bad) - 5} 条失效链接")
        finally:
            self._check_stop = None
            self._set_browser_lock(False)
            self.append_log("info", "校验结束，浏览器选择已恢复")

    def _bad_check_results(self) -> dict[str, validate.CheckResult]:
        """上次校验中明确失效的链接。"""
        return {url: result for url, result in self._check_results.items()
                if result.status == "bad"}

    def filter_bad_bookmarks(self) -> None:
        bad = self._bad_check_results()
        if not bad:
            self.append_log("warn", "还没有失效链接；请先执行校验")
            return
        self._on_status_filter("bad")
        self.append_log("info", f"已筛选失效书签：{len(bad)} 条")

    def archive_bad_bookmarks(self) -> None:
        """把当前书签源中已判失效的链接移动到“失效归档”文件夹。"""
        bad_urls = set(self._bad_check_results())
        if not bad_urls:
            self.append_log("warn", "还没有失效链接；请先执行校验")
            return
        entry = self.current
        if entry is None or entry.tree is None:
            self.append_log("warn", "请先选择一个已读取的书签源")
            return
        archive = next((c for c in entry.tree.children
                        if c.is_folder and c.name == "失效归档"), None)
        if archive is None:
            archive = Bookmark(name="失效归档")
            entry.tree.children.append(archive)
        moved = 0
        for node in list(entry.tree.iter_sites()):
            if node.url not in bad_urls:
                continue
            parent = self._parent_of(node)
            if parent is archive:
                continue
            if parent is not None:
                parent.children.remove(node)
            archive.children.append(node)
            moved += 1
        if not moved:
            self.append_log("info", "当前书签源没有需要归档的失效链接")
            return
        self._fill_tree()
        self._refresh_entry_counts()
        self.append_log("success", f"已归档 {moved} 条失效书签到“失效归档”"
                                   "（写回浏览器后生效）")
        self.set_status(f"已归档 {moved} 条失效书签", 0)

    def export_bad_list(self) -> None:
        bad = self._bad_check_results()
        if not bad:
            self.append_log("warn", "还没有失效链接；请先执行校验")
            return
        path, _selected = QFileDialog.getSaveFileName(
            self, "导出失效清单", "失效书签清单.tsv",
            "TSV 文件 (*.tsv);;文本文件 (*.txt)")
        if not path:
            return

        def cell(text: str) -> str:
            return str(text).replace("\t", " ").replace("\r", " ").replace("\n", " ")

        lines = ["名称\t网址\t状态\t详情"]
        if self.current is not None and self.current.tree is not None:
            for node in self.current.tree.iter_sites():
                result = bad.get(node.url)
                if result is not None:
                    lines.append("\t".join(cell(x) for x in (
                        node.name, node.url, result.label, result.detail)))
        else:
            for url, result in bad.items():
                lines.append("\t".join(cell(x) for x in (
                    "", url, result.label, result.detail)))
        try:
            Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
            self.append_log("success", f"已导出 {len(lines) - 1} 条失效书签到 {path}")
        except OSError as exc:
            self.append_log("error", f"失效清单导出失败：{exc}")
            QMessageBox.warning(self, "导出失败", str(exc))

    def recheck_bad_links(self) -> None:
        urls = list(self._bad_check_results())
        if not urls:
            self.append_log("warn", "还没有失效链接；请先执行校验")
            return
        self.append_log("info", f"重新校验 {len(urls)} 条失效链接…")
        self._start_check(urls)

    # ==================================================================
    # 手动添加
    # ==================================================================
    def add_browser_manual(self) -> None:
        dlg = DLG.AddBrowserDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        hit = getattr(dlg, "hit", None)
        if hit is None:
            return
        added = 0
        for prof in hit.profiles:
            entry = BrowserEntry(
                name=f"{hit.spec.name} · {prof.profile_name}（手动）",
                color=hit.spec.color, source=hit.spec.key,
                kind="firefox" if hit.spec.fmt == "firefox-sqlite" else "chromium",
                profile=prof, sites=prof.sites, folders=prof.folders,
                encrypted=prof.encrypted, readable=prof.readable, error=prof.error,
                version="手动添加", location=drive_label(prof.bookmark_file))
            self.entries.append(entry)
            added += 1
        self._rebuild_browser_list()
        self._refresh_combos()
        self._refresh_stats()
        self.set_stat("browsers", str(len({e.source for e in self.entries})))
        self.append_log("success", f"已手动添加 {added} 个书签源：{hit.spec.name}")
        if self.browser_list.count():
            self.browser_list.setCurrentRow(self.browser_list.count() - 1)

    # ==================================================================
    # HTML 导入 / 导出
    # ==================================================================
    def import_html(self, path: str | Path | None = None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(
                self, "选择 HTML 书签文件", str(Path.home()),
                "书签 HTML (*.html *.htm);;所有文件 (*)")
        if not path:
            return
        # 大文件的解析可能要几百毫秒到数秒，放在 UI 线程会卡住窗口；
        # 这里丢到后台线程，解析完成后再回主线程弹选择框。
        self._html_seq += 1
        token = self._html_seq
        self.append_log("info", f"正在解析 HTML 书签：{path}")
        self.set_status(f"正在解析 {Path(path).name}…", 15)

        def work() -> None:
            try:
                tree, count = html_io.import_html(path)
                self.html_parsed.emit(token, path, tree, count, "")
            except Exception as exc:  # noqa: BLE001
                self.html_parsed.emit(token, path, None, 0,
                                      f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True, name="html-import").start()

    def _on_html_parsed(self, token: int, path: str, tree, count: int,
                        error: str) -> None:
        if token != self._html_seq:          # 更晚的一次导入已开始，丢弃旧结果
            return
        if error or tree is None:
            self.set_status("解析失败", 0)
            self.append_log("error", f"解析失败：{error}")
            QMessageBox.critical(self, "导入失败", f"无法解析该 HTML 文件：\n{error}")
            return
        if count == 0:
            self.set_status("该文件里没有书签", 0)
            self.append_log("warn", "该文件里没有解析到书签")
            return
        self.append_log("success", f"解析完成：{count} 条书签、{tree.count_folders()} 个文件夹")

        dlg = DLG.HtmlSelectDialog(tree, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self.set_status("已取消 HTML 导入", 0)
            self.append_log("info", "已取消 HTML 导入")
            return
        chosen = dlg.chosen_tree()
        if chosen.count_sites() == 0:
            self.set_status("没有勾选任何书签", 0)
            self.append_log("warn", "没有勾选任何书签")
            return

        entry = BrowserEntry(
            name=f"HTML 文件 · {Path(path).name}", color="#8B5CF6", source="html",
            kind="html", html_path=Path(path), sites=chosen.count_sites(),
            folders=chosen.count_folders(), readable=True, version="HTML 文件",
            location=drive_label(Path(path)), tree=chosen)
        self.entries = [e for e in self.entries
                        if not (e.is_file_source and e.path == entry.path)]
        self.entries.append(entry)
        self._rebuild_browser_list()
        self._refresh_combos()
        self._refresh_stats()          # 顶部“书签总数”随之刷新
        self.browser_list.setCurrentRow(self.entries.index(entry))
        self.set_status(f"已导入 {entry.sites} 条书签", 0)
        self.append_log("success", f"已作为书签源加入：{entry.name}（{entry.sites} 条）；"
                                   f"可在“源”里选中它，再用“导入到目标浏览器”写入其他浏览器")

    def _export_tree(self, tree: Bookmark, default_name: str) -> None:
        default = str(self.work_dir / default_name)
        path, _ = QFileDialog.getSaveFileName(self, "导出为 HTML 书签文件", default,
                                              "书签 HTML (*.html)")
        if not path:
            return
        try:
            count = html_io.export_html(tree, path)
        except OSError as exc:
            self.append_log("error", f"导出失败：{exc}")
            return
        self.append_log("success", f"已导出 {count} 条书签到 {path}")
        self.set_status(f"已导出 {count} 条书签", 0)

    def export_html(self) -> None:
        entry = self.current
        if entry is None or entry.tree is None:
            self.append_log("warn", "请先选择一个已读取的书签源，再导出")
            return
        safe = "".join(ch for ch in entry.name if ch not in '\\/:*?"<>|').strip()
        self._export_tree(entry.tree, f"{safe or 'bookmarks'}_{datetime.now():%Y%m%d}.html")

    def export_selected(self) -> None:
        # 选定具体状态时：导出范围 = 当前过滤结果（而不是树上的选中项）
        if getattr(self, "status_filter", "all") != "all":
            entry = self.current
            if entry is None or entry.tree is None:
                self.append_log("warn", "请先选择一个已读取的书签源")
                return
            mode = self.status_filter
            urls = {node.url for node in entry.tree.iter_sites()
                    if (res := self._check_results.get(node.url)) and res.status == mode}
            if not urls:
                self.append_log("warn", "当前过滤结果为空，没有可导出的书签")
                return
            filtered = html_io.filter_tree(entry.tree, keep_urls=urls)
            label = {"ok": "有效", "warn": "存疑", "bad": "失效"}.get(mode, mode)
            self._export_tree(
                filtered, f"{label}书签_{datetime.now():%Y%m%d_%H%M}.html")
            return

        picked = self._selected_nodes()
        if not picked:
            self.append_log("warn", "请先在书签树中选择要导出的条目")
            return
        root = make_root("选中的书签")
        for _item, node in picked:
            root.children.append(node.clone(True))
        self._export_tree(root, f"选中书签_{datetime.now():%Y%m%d_%H%M}.html")

    def remove_imported_html(self) -> None:
        """从列表中移除当前选中的已导入 HTML 文件（不删除磁盘原文件）。"""
        entry = self.current
        if entry is None or not entry.is_file_source:
            self.append_log("warn", "请先在左侧列表中选择一个已导入的 HTML 文件")
            return
        self._remove_html_entry(entry)

    def _remove_html_entry(self, entry) -> None:
        """移除指定的 HTML 导入项，并同步列表 / 下拉框 / 书签树状态。"""
        if entry is None or not entry.is_file_source:
            return
        was_current = self.current is entry
        self.entries = [e for e in self.entries if e is not entry]
        if was_current:
            self.current = None
            self.favicon_loader.stop()
            self._favicon_timer.stop()
            self._favicon_items.clear()
            self._favicon_pending.clear()
            self.tree.clear()
            self._tree_nodes.clear()
            self._show_detail(None)
            self.tree_title.setText("书签树")
            self.tree_sub.setText("选择左侧浏览器查看书签")
        self._rebuild_browser_list()
        self._refresh_combos()
        self._refresh_stats()
        self.append_log("info", f"已移除导入的 HTML 文件：{entry.name}（原文件未删除）")

    def _browser_list_menu(self, pos) -> None:
        """“已识别的浏览器”列表右键菜单：HTML 导入项可移除。"""
        from PyQt6.QtWidgets import QMenu

        item = self.browser_list.itemAt(pos)
        if item is None:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        if entry is None or not entry.is_file_source:
            return
        menu = QMenu(self)
        act = menu.addAction("移除导入")
        act.triggered.connect(lambda: self._remove_html_entry(entry))
        menu.exec(self.browser_list.viewport().mapToGlobal(pos))

    # ==================================================================
    # 跨浏览器导入 / 清空 / 写入
    # ==================================================================
    def import_to_target(self) -> None:
        src, dst = self._current_pair()
        if src is None or dst is None:
            self.append_log("warn", "请先选择源浏览器和目标浏览器")
            return
        if src is dst:
            self.append_log("error", "源浏览器与目标浏览器不能相同")
            return
        if src.tree is None:
            self.append_log("warn", f"{src.name} 的书签尚未读取，请先在左侧点选它")
            return
        if not dst.readable or dst.encrypted:
            reason = "加密/私有格式，暂不支持写入" if dst.encrypted else dst.error
            self.append_log("error", f"{dst.name} 暂不支持写入：{reason}")
            return
        if self._same_source(src, dst):
            self.append_log("error", "源浏览器与目标浏览器指向同一个书签文件")
            return
        # 追加导入必须基于目标现有书签合并。扫描阶段只统计条数、不加载 tree，
        # 旧实现此时用一个空根 merge，写入后目标原有书签被整体替换 —— 名为
        # “追加”实为“覆盖”。这里异步读取目标，读不到就中止，绝不静默覆盖，
        # 也不再阻塞 UI 线程。
        if self.rb_append.isChecked() and dst.tree is None:
            if dst.profile is None:
                self.append_log("error", f"{dst.name} 没有可读取的书签文件")
                return
            self.set_status(f"正在读取目标 {dst.name}…", 10)
            self.append_log("info", f"正在读取目标 {dst.name} 的现有书签…")

            def after_load(loaded, error):
                if error or loaded is None or loaded.tree is None:
                    message = error or "未知错误"
                    self.append_log("error", f"目标 {dst.name} 自动读取失败：{message}")
                    QMessageBox.warning(
                        self, "无法追加导入",
                        f"目标浏览器的书签尚未载入，且自动读取失败：\n{message}\n\n"
                        "请先在左侧点选目标浏览器完成读取，再重试。")
                    return
                self._rebuild_browser_list()
                self._refresh_combos()
                self._do_import(src, dst)

            self.start_load(dst, on_done=after_load)
            return
        self._do_import(src, dst)

    @staticmethod
    def _folder_paths(root: Bookmark | None) -> set[str]:
        """收集树中所有文件夹的完整路径，用于同名文件夹合并预览。"""
        found: set[str] = set()
        if root is None:
            return found
        stack = [(child, "") for child in reversed(root.children)]
        while stack:
            node, prefix = stack.pop()
            if node.is_folder:
                path = f"{prefix}/{node.name}".strip("/")
                found.add(path)
                stack.extend((child, path) for child in reversed(node.children))
        return found

    @staticmethod
    def _import_diff(src: Bookmark | None, dst: Bookmark | None) -> dict[str, set[str]]:
        """按 URL 计算导入差异；纯函数，便于测试与确认框复用。"""
        src_urls = [s.url for s in src.iter_sites() if s.url] if src is not None else []
        dst_urls = [s.url for s in dst.iter_sites() if s.url] if dst is not None else []
        src_set, dst_set = set(src_urls), set(dst_urls)
        return {
            "added": src_set - dst_set,
            "removed": dst_set - src_set,
            "overlap": src_set & dst_set,
            "src_duplicates": {url for url, n in Counter(src_urls).items() if n > 1},
            "merged_folders": (MainWindow._folder_paths(src)
                               & MainWindow._folder_paths(dst)),
        }

    @staticmethod
    def _format_diff(items: set[str], limit: int = 6) -> str:
        ordered = sorted(items)
        if not ordered:
            return "    （无）"
        text = "\n".join(f"    · {url}" for url in ordered[:limit])
        if len(ordered) > limit:
            text += f"\n    · …另有 {len(ordered) - limit} 条"
        return text

    def _do_import(self, src: BrowserEntry, dst: BrowserEntry) -> None:
        """确认并执行实际的覆盖 / 追加写入。"""
        overwrite = self.rb_overwrite.isChecked()
        mode = "覆盖导入" if overwrite else "追加导入"
        keyword = "覆盖导入" if overwrite else "导入"
        diff = self._import_diff(src.tree, dst.tree)
        overlap_label = "保留（源与目标相同）" if overwrite else "重复（追加后会并存）"
        lines = [
            f"即将把 {src.name} 的 {src.sites} 条书签{mode}到 {dst.name}",
            f"源：{src.path}",
            f"目标：{dst.path}（现有 {dst.sites} 条）",
            "差异预览（按 URL）：",
            f"新增 {len(diff['added'])} 条：\n{self._format_diff(diff['added'])}",
            f"{overlap_label} {len(diff['overlap'])} 条：\n"
            f"{self._format_diff(diff['overlap'])}",
        ]
        if overwrite:
            lines.append(f"删除 {len(diff['removed'])} 条：\n"
                         f"{self._format_diff(diff['removed'])}")
        else:
            lines.append(f"同名文件夹合并 {len(diff['merged_folders'])} 个：\n"
                         + ("\n".join("    · " + p for p in sorted(diff["merged_folders"])[:6])
                            or "    （无）"))
        lines.append(f"源内重复 URL {len(diff['src_duplicates'])} 个：\n"
                     f"{self._format_diff(diff['src_duplicates'])}")
        lines.append("操作前会自动备份目标书签文件，可在“备份与恢复”中一键还原。")
        dlg = DLG.ConfirmDialog("确认导入书签", lines, keyword=keyword, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self.append_log("info", f"已取消{mode}")
            return
        try:
            if dst.profile is not None:
                backup = browsers.backup_file(dst.profile.bookmark_file, self.backup_dir)
                if backup:
                    self.append_log("info", f"已自动备份目标书签 → {backup.name}")
            if self.rb_overwrite.isChecked():
                tree = src.tree.clone(True)
            else:
                tree = dst.tree.clone(True) if dst.tree is not None else make_root("书签栏")
                tree.merge(src.tree, dedup=False)
            self._write_entry(dst, tree)
        except NotImplementedError as exc:
            self.append_log("error", str(exc))
            QMessageBox.information(self, "暂不支持", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self.append_log("error", f"导入失败：{type(exc).__name__}: {exc}")
            QMessageBox.critical(self, "导入失败", f"{type(exc).__name__}: {exc}")
            return
        dst.tree = tree
        dst.sites = tree.count_sites()
        dst.folders = tree.count_folders()
        dst.dirty = False
        if self.current is dst:
            self.tree_sub.setText(f"{dst.sites} 条书签 · {dst.folders} 个文件夹")
            self._fill_tree()
        self._rebuild_browser_list()
        self._refresh_combos()
        self._refresh_stats()
        self._refresh_backup_count()
        self._prune_backups()
        self.append_log("success", f"{mode}完成：{src.name} → {dst.name}，"
                                   f"目标现有 {dst.sites} 条书签")

    def clear_target(self) -> None:
        _src, dst = self._current_pair()
        if dst is None:
            self.append_log("warn", "请先选择目标浏览器")
            return
        if not dst.readable or dst.encrypted or dst.profile is None:
            self.append_log("error", f"{dst.name} 暂不支持写入")
            return
        lines = [
            f"即将清空 {dst.name} 的全部书签",
            f"目标：{dst.path}（现有 {dst.sites} 条）",
            "清空前会自动备份，可从“备份与恢复”中还原。",
        ]
        dlg = DLG.ConfirmDialog("确认清空书签", lines, keyword="清空", parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            self.append_log("info", "已取消清空")
            return
        try:
            backup = browsers.backup_file(dst.profile.bookmark_file, self.backup_dir)
            if backup:
                self.append_log("info", f"已自动备份 → {backup.name}")
            self._write_entry(dst, make_root("书签栏"))
        except Exception as exc:  # noqa: BLE001
            self.append_log("error", f"清空失败：{type(exc).__name__}: {exc}")
            return
        # 写回时 _write_entry 已把 dst.tree 换成空根；这里按实际树重算，
        # 并补上旧实现漏掉的 _refresh_combos（否则下拉框仍显示旧的“N 条”）。
        dst.sites = dst.tree.count_sites() if dst.tree else 0
        dst.folders = dst.tree.count_folders() if dst.tree else 0
        dst.dirty = False
        if self.current is dst:
            self.tree_sub.setText(f"{dst.sites} 条书签 · {dst.folders} 个文件夹")
            self._fill_tree()
        self._rebuild_browser_list()
        self._refresh_combos()
        self._refresh_stats()
        self._refresh_backup_count()
        self._prune_backups()
        self.append_log("success", f"已清空 {dst.name} 的书签")

    def _write_entry(self, entry: BrowserEntry, tree: Bookmark) -> None:
        if entry.profile is None:
            raise ValueError("该条目没有可写入的目标文件")
        if entry.kind == "firefox":
            browsers.write_firefox(entry.profile.bookmark_file, tree)
        else:
            browsers.write_chromium(entry.profile.bookmark_file, tree, entry.source)
        entry.tree = tree
        entry.dirty = False
        self.append_log("info", f"已写入文件：{entry.profile.bookmark_file}")

    def write_current(self) -> None:
        entry = self.current
        if entry is None or entry.tree is None:
            self.append_log("warn", "没有可写入的书签源")
            return
        if entry.is_file_source:
            self.append_log("warn", "HTML 文件源不支持写回，请用“导出 HTML”")
            return
        if not entry.readable or entry.encrypted:
            self.append_log("error", "该浏览器书签为加密/私有格式，暂不支持写回")
            return
        dlg = DLG.ConfirmDialog(
            "确认写入浏览器",
            [f"即将把内存中的 {entry.tree.count_sites()} 条书签写回 {entry.name}",
             f"目标文件：{entry.profile.bookmark_file}",
             "写入前会自动备份原文件。"],
            keyword="写入", danger=False, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            backup = browsers.backup_file(entry.profile.bookmark_file, self.backup_dir)
            if backup:
                self.append_log("info", f"已自动备份 → {backup.name}")
            self._write_entry(entry, entry.tree)
            entry.sites = entry.tree.count_sites()
            entry.folders = entry.tree.count_folders()
            self.tree_sub.setText(f"{entry.sites} 条书签 · {entry.folders} 个文件夹")
            self._rebuild_browser_list()
            self._refresh_combos()
            self._refresh_stats()
            self._refresh_backup_count()
            self._prune_backups()
            self.append_log("success", f"已写入 {entry.name}（{entry.sites} 条）")
            self.set_status("写入完成", 0)
        except Exception as exc:  # noqa: BLE001
            self.append_log("error", f"写入失败：{type(exc).__name__}: {exc}")

    # ==================================================================
    # 备份与恢复
    # ==================================================================
    @staticmethod
    def _backup_urls(path: Path) -> set[str]:
        """读取一份备份快照中的 URL 集合；兼容 Chromium JSON 与 Firefox SQLite。"""
        try:
            with open(path, "rb") as stream:
                head = stream.read(16)
            if head.startswith(b"SQLite format 3"):
                tree = browsers.read_firefox(path)
            else:
                tree = browsers.read_chromium(path)
            return {site.url for site in tree.iter_sites() if site.url}
        except Exception:  # noqa: BLE001 - 坏备份只对比为空，不影响主流程
            return set()

    def _show_backup_diff(self, old: Path, new: Path) -> None:
        old_urls = self._backup_urls(old)
        new_urls = self._backup_urls(new)
        added = new_urls - old_urls
        removed = old_urls - new_urls
        DLG.BackupCompareDialog(old.name, new.name, added, removed, self).exec()

    def open_backups(self) -> None:
        dlg = DLG.BackupDialog(self.backup_dir, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if dlg.compare_request is not None:
            self._show_backup_diff(*dlg.compare_request)
            return
        if dlg.restore_target is None:
            return
        entry = self.current
        if entry is None or entry.profile is None:
            self.append_log("warn", "请先在左侧选择要恢复到哪个浏览器")
            return
        target = entry.profile.bookmark_file
        src = dlg.restore_target
        dlg2 = DLG.ConfirmDialog(
            "确认从备份恢复",
            [f"即将用备份覆盖 {entry.name} 的书签文件",
             f"备份：{src.name}",
             f"目标：{target}",
             "覆盖前会先把当前文件另存一份，避免误操作。"],
            keyword="恢复", parent=self)
        if dlg2.exec() != QDialog.DialogCode.Accepted:
            return
        if not _backup_kind_matches(entry.kind, src):
            self.append_log("error", f"备份类型与目标不匹配，已拒绝恢复：{src.name}")
            QMessageBox.warning(
                self, "无法恢复",
                "这份备份与目标书签文件的类型不一致\n"
                "（例如把 Chromium 的 JSON 备份覆盖到 Firefox 的 places.sqlite 上），\n"
                "已取消操作，目标文件未被修改。")
            return
        try:
            import shutil
            browsers.backup_file(target, self.backup_dir)
            shutil.copy2(src, target)
            # SQLite 的 -wal/-shm 要与主库一起恢复；目标侧多余的 WAL 必须删掉，
            # 否则它会用旧事务覆盖刚恢复的主库内容。
            for suffix in ("-wal", "-shm"):
                side_src = Path(str(src) + suffix)
                side_dst = Path(str(target) + suffix)
                try:
                    if side_src.exists():
                        shutil.copy2(side_src, side_dst)
                    elif side_dst.exists():
                        side_dst.unlink()
                except OSError:
                    pass
            self._refresh_backup_count()
            self._prune_backups()
            self.append_log("success", f"已从备份恢复 {entry.name}：{src.name}")
            entry.tree = None
            self.start_load(entry)
        except Exception as exc:  # noqa: BLE001
            self.append_log("error", f"恢复失败：{type(exc).__name__}: {exc}")

    # ==================================================================
    # 加密书签诊断 / 导出引导
    # ==================================================================
    def _find_exported_html(self, entry: BrowserEntry,
                            roots: list[Path] | None = None) -> list[Path]:
        """在常见导出目录里查找浏览器导出的书签 HTML。"""
        if roots is None:
            home = Path.home()
            roots = [home / "Documents", home / "Desktop", home / "Downloads"]
            if entry.profile is not None and getattr(entry.profile, "profile_dir", None):
                roots.append(Path(entry.profile.profile_dir).parent)
        patterns = ("bookmarks*.html", "favorites*.html", "收藏*.html",
                    "导出*.html", "*书签*.html")
        found: list[Path] = []
        seen: set[Path] = set()
        for root in roots:
            root = Path(root)
            if not root.exists():
                continue
            for pattern in patterns:
                for path in root.rglob(pattern):
                    if path.is_file() and path not in seen:
                        seen.add(path)
                        found.append(path)
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)[:20]

    def guide_encrypted_export(self, roots: list[Path] | None = None) -> None:
        entry = self.current
        if entry is None or not (entry.encrypted
                                 or (not entry.readable and "加密" in (entry.error or ""))):
            entry = next((e for e in self.entries if e.encrypted
                          or (not e.readable and "加密" in (e.error or ""))), None)
        if entry is None:
            self.append_log("warn", "当前没有检测到私有加密格式的书签源")
            return
        candidates = self._find_exported_html(entry, roots=roots)
        dlg = DLG.ExportGuideDialog(entry.name, candidates, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        path = dlg.selected_path()
        if path is None:
            self.append_log("warn", "没有选中可导入的 HTML 文件")
            return
        self.append_log("info", f"从导出引导导入 HTML：{path}")
        self.import_html(path)

    def diagnose_encrypted(self) -> None:
        """对（任意）书签文件做解密诊断：识别加密方式，或给出可反馈的报告。"""
        start = ""
        entry = self.current
        if entry is not None and entry.profile is not None:
            start = str(entry.profile.bookmark_file)
        path, _ = QFileDialog.getOpenFileName(
            self, "选择要诊断的书签文件", start,
            "书签文件 (Bookmarks Bookmarks.bak places.sqlite);;所有文件 (*)")
        if not path:
            return
        target = Path(path)
        self.append_log("info", f"开始诊断加密书签：{target}")
        try:
            from core import secure
            report = secure.diagnose(target)
        except Exception as exc:  # noqa: BLE001
            self.append_log("error", f"诊断失败：{type(exc).__name__}: {exc}")
            return
        ok = "✅ 成功" in report or "明文 JSON" in report
        for line in report.splitlines():
            self.append_log("success" if ok else "warn", f"  诊断 │ {line}")
        if ok:
            self.append_log("success", "诊断完成：该文件可以读取；"
                                       "若是加密内核，请重新扫描后即可载入书签")
        else:
            self.append_log("warn", "诊断完成：未能识别加密方式，"
                                    "请把上面的报告反馈给开发者以补上该内核")
        text = report if len(report) < 4000 else report[:4000] + "\n…（完整内容见日志）"
        box = QMessageBox(self)
        box.setWindowTitle("加密书签诊断报告")
        box.setIcon(QMessageBox.Icon.Information if ok else QMessageBox.Icon.Warning)
        box.setText("已识别的加密方式" if ok else "未能识别加密方式")
        box.setDetailedText(text)
        box.setInformativeText(f"文件：{target.name}\n"
                               + ("可以直接读取了。" if ok
                                  else "可把详细内容反馈给开发者补充支持。"))
        box.exec()

    # ==================================================================
    # 帮助
    # ==================================================================
    def show_help(self) -> None:
        QMessageBox.information(
            self, "使用说明",
            "1. 启动后自动扫描本机所有浏览器（含装在非系统盘的便携版）；\n"
            "   也可点“手动添加”指定书签文件或目录。\n"
            "2. 在左侧点选浏览器即可查看它的书签树；加密内核会被标记，\n"
            "   软件会自动尝试解密（搜狗 QBCI、360 sefav 等私有格式暂不支持，\n"
            "   可先用该浏览器自带的“导出收藏夹”导出 HTML，再用“导入 HTML”加入）。\n"
            "3. “源 / 目标”下拉用于跨浏览器导入：覆盖导入（默认，先备份再替换）\n"
            "   或追加导入（保留原有，同名文件夹合并）。\n"
            "4. “⇩ 导入 HTML / ⇧ 导出 HTML”处理 HTML 书签文件，导入时可勾选部分条目。\n"
            "5. 书签树支持右键菜单、双击打开、批量校验链接有效性（状态列显示结果）；\n"
            "   编辑后需用“文件 → 写入浏览器”才会保存到文件（写入前自动备份）。\n"
            "6. 所有删除 / 清空 / 导入 / 写入前都会自动备份，可在“备份与恢复”里还原。")

    def show_about(self) -> None:
        dlg = DLG.AboutDialog(
            APP_VERSION, self, data_dir=str(self.work_dir),
            base_dir=str(self.base_dir), backup_dir=str(self.backup_dir))
        dlg.exec()


def _qt_version() -> str:
    try:
        from PyQt6.QtCore import QT_VERSION_STR
        return QT_VERSION_STR
    except Exception:  # noqa: BLE001
        return "?"


def _pyqt_version() -> str:
    try:
        from PyQt6.QtCore import PYQT_VERSION_STR
        return PYQT_VERSION_STR
    except Exception:  # noqa: BLE001
        return "?"


# ==========================================================================
# 入口
# ==========================================================================
def run_selftest(report_path: Path) -> int:
    """不弹窗口的功能自检：扫描 / HTML 往返 / 加密往返 / 路径。

    打包成 exe 后没有控制台，结果写入日志文件，便于验证"打包版功能是否正常"。
    """
    import gzip
    import json

    lines: list[str] = []
    failures = 0

    def log(text: str) -> None:
        lines.append(text)

    def check(label: str, ok: bool, extra: str = "") -> None:
        nonlocal failures
        if not ok:
            failures += 1
        log(f"  [{'OK ' if ok else 'FAIL'}] {label}{(' — ' + extra) if extra else ''}")

    log(f"书签管理器 v{APP_VERSION} 自检报告  {datetime.now():%Y-%m-%d %H:%M:%S}")
    log(f"运行形态：{'打包 exe' if paths.is_frozen() else '源码'} | "
        f"程序目录：{paths.app_dir()}")
    log(f"数据目录：{paths.data_dir()} | 备份目录：{paths.backup_dir()}")
    log(f"Python {sys.version.split()[0]} | Qt {_qt_version()}")

    try:
        log("\n[1] 浏览器扫描")
        hits = browsers.scan(stats=True, include_encrypted=True)
        total = sum(p.sites for h in hits for p in h.profiles if p.readable)
        for hit in hits:
            for prof in hit.profiles:
                state = "可读" if prof.readable else ("加密" if prof.encrypted else "失败")
                log(f"  {hit.spec.name:16s} {prof.profile_name:12s} "
                    f"{prof.sites:5d} 条 [{state}]")
        check("扫描到浏览器书签源", bool(hits), f"{len(hits)} 个安装 / {total} 条书签")

        log("\n[2] HTML 导出 / 导入往返")
        sample = make_root("自检")
        sample.children.append(Bookmark(name="示例站点 & 测试", url="https://example.com/a"))
        folder = Bookmark(name="子文件夹")
        folder.children.append(Bookmark(name="第二站", url="https://example.com/b"))
        sample.children.append(folder)
        import shutil
        import uuid
        tmp = paths.data_dir() / f"_selftest_{uuid.uuid4().hex[:8]}"
        try:
            tmp.mkdir(parents=True, exist_ok=True)
            out = tmp / "t.html"
            count = html_io.export_html(sample, out)
            back, count2 = html_io.import_html(out)
            check("导出与回读条数一致", count == 2 and count2 == 2, f"{count} → {count2}")
            check("文件夹结构保持", back.count_folders() == sample.count_folders())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)   # 清不掉也不影响自检结论

        log("\n[3] 加密书签编解码往返")
        payload = json.dumps({"checksum": "", "roots": {"bookmark_bar": {
            "children": [{"name": "加密测试", "type": "url", "url": "https://e.com/x"}],
            "type": "folder", "name": "书签栏", "id": "1", "guid": "g",
            "date_added": "13300000000000000", "date_modified": "13300000000000000"},
            "other": {"children": [], "type": "folder", "name": "其他书签", "id": "2",
                      "guid": "g2", "date_added": "0", "date_modified": "0"},
            "synced": {"children": [], "type": "folder", "name": "移动设备书签", "id": "3",
                       "guid": "g3", "date_added": "0", "date_modified": "0"}},
            "version": 1}, ensure_ascii=False).encode("utf-8")
        cases = {
            "明文": payload,
            "gzip": gzip.compress(payload, mtime=0),
            "单字节异或": secure.xor_bytes(payload, b"\x5a"),
            "多字节密钥": secure.xor_bytes(payload, b"keyzz"),
            "头部前缀": b"SEBK\x00\x00\x00\x01" + payload,
        }
        for name, blob in cases.items():
            try:
                decoded = secure.decode_bookmarks(blob, name)
                ok = decoded.data.get("roots", {}).get("bookmark_bar", {}).get(
                    "children", [{}])[0].get("name") == "加密测试"
            except Exception as exc:  # noqa: BLE001
                ok = False
                log(f"    {name}: 异常 {type(exc).__name__}: {exc}")
            check(f"解密形态「{name}」", ok,
                  "" if ok else "未能正确解出")

        log("\n[4] 链接校验模块")
        results = validate.check_many(["https://www.example.com/"], workers=2)
        ok = any(r.status == "ok" for r in results.values())
        check("可完成一次真实链接校验", bool(results),
              f"example.com → {list(results.values())[0].label if results else '无结果'}"
              + ("" if ok else "（可能无外网，非打包问题）"))

        log("\n[5] 界面控件与图形资源")
        controls_dir = paths.resource_dir() / "assets" / "controls"
        svg_count = len(list(controls_dir.glob("*.svg"))) if controls_dir.is_dir() else 0
        check("单选/复选控件图形齐备", svg_count >= 24, f"{svg_count} 个 SVG")
        icon_file = paths.resource_dir() / "assets" / "icon_128.png"
        check("标题栏图标已随包发布", icon_file.exists(), str(icon_file))
        try:
            from PyQt6.QtWidgets import QApplication as _QApp
            log(f"  QApplication.instance() = {_QApp.instance()!r}")
            if _QApp.instance() is None:
                _app_here = _QApp([sys.argv[0] if sys.argv else "书签管理器"])
                log(f"  已创建 QApplication：{_QApp.instance()!r}")
            win = MainWindow(auto_scan=False)
            check("默认导入模式为「覆盖导入」", win.rb_overwrite.isChecked())
            check("「追加导入」默认未选中", not win.rb_append.isChecked())
            check("窗口置顶默认关闭", not win.pin_btn.isChecked())
            check("主题默认浅色", not TH.tokens().dark)
            check("书签树/详情面板已构建", win.tree is not None and win.ed_name is not None)
            win.close()
        except Exception as exc:  # noqa: BLE001
            import traceback
            log("  [5] 异常：" + traceback.format_exc())
            check("界面实例化", False, f"{type(exc).__name__}: {exc}")
    except Exception as exc:  # noqa: BLE001
        import traceback
        log("\n自检过程中出现异常：")
        log(traceback.format_exc())
        failures += 1

    log("")
    log(f"结论：{'全部通过' if failures == 0 else f'有 {failures} 项未通过'}")
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
    print("\n".join(lines))
    return 0 if failures == 0 else 1


def main() -> int:
    # 用法：
    #   python main.py                                正常启动
    #   python main.py --no-scan                      启动时不自动扫描
    #   python main.py --theme=dark                   指定主题启动
    #   python main.py --selftest[=报告路径]           无界面功能自检（打包版验证用）
    #   python main.py --shot=预览.png [--size=WxH]   自截图后退出（自检用）
    #   python main.py --demo --shot=图.png           用合成数据截图（README 用，不读真实书签）
    shot = ""
    size: tuple[int, int] | None = None
    theme = "light"
    auto_scan = True
    selftest = ""
    demo = False
    for arg in sys.argv[1:]:
        if arg.startswith("--shot"):
            shot = arg.split("=", 1)[1] if "=" in arg else "preview.png"
        elif arg.startswith("--size="):
            w, _, h = arg.split("=", 1)[1].partition("x")
            if w.isdigit() and h.isdigit():
                size = (int(w), int(h))
        elif arg.startswith("--theme="):
            theme = arg.split("=", 1)[1]
        elif arg.startswith("--selftest"):
            selftest = arg.split("=", 1)[1] if "=" in arg else "selftest.log"
        elif arg == "--no-scan":
            auto_scan = False
        elif arg == "--demo":
            demo = True
    argv = [a for a in sys.argv
            if not a.startswith(("--shot", "--size", "--theme", "--selftest"))
            and a not in ("--no-scan", "--demo")]

    # 打包成窗口程序后没有控制台，把输出落到文件，便于排查
    if paths.is_frozen():
        try:
            log_path = paths.data_dir() / "书签管理器_运行日志.txt"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            stream = open(log_path, "a", encoding="utf-8", buffering=1)
            sys.stdout = stream
            sys.stderr = stream
        except OSError:
            pass

    if selftest:
        report = Path(selftest)
        if not report.is_absolute():
            report = paths.data_dir() / report
        return run_selftest(report)

    # 任务栏图标：必须先把本进程注册成独立应用，
    # 否则 Windows 会把窗口归到 python.exe 那一组、显示它的图标
    ICON.set_taskbar_app_id()

    app = QApplication(argv)
    # 单实例保护：两个实例同时编辑 / 写回同一个书签文件会互相覆盖。
    # 锁文件放在系统临时目录，避免在程序目录里留下文件。
    # 截图模式是只读的，且常在已开着一个实例时运行，因此跳过锁。
    import tempfile

    from PyQt6.QtCore import QLockFile

    lock = None
    if not shot:
        lock = QLockFile(str(Path(tempfile.gettempdir()) / "书签管理器.lock"))
        lock.setStaleLockTime(30_000)    # 进程异常退出后 30 秒可自动接管
        if not lock.tryLock(100):
            QMessageBox.information(None, "书签管理器",
                                    "书签管理器已经在运行。\n"
                                    "请在任务栏切换到已打开的窗口。")
            return 0
    app.setApplicationName("书签管理器")
    app.setApplicationDisplayName("书签管理器")
    app.setDesktopFileName("BookmarkManager")
    if shot:
        ensure_cjk_font(app)             # 离屏渲染前补齐中文字体，避免整屏方框
    app_icon = ICON.app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)          # 应用级图标：对话框与任务栏都取它
    TH.set_theme(theme)
    app.setStyleSheet(stylesheet())
    win = MainWindow(auto_scan=auto_scan, demo=demo)
    if size:
        win.resize(*size)
    win.show()

    if shot:
        from PyQt6.QtCore import QTimer

        delay = int(os.environ.get("DSH_SHOT_DELAY", "2600"))

        def snap() -> None:
            win.raise_()
            win.activateWindow()
            app.processEvents()
            ok = win.grab().save(shot, "PNG")
            print("screenshot:", shot, "ok" if ok else "FAILED", flush=True)
            app.quit()

        QTimer.singleShot(delay, snap)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
