# -*- coding: utf-8 -*-
"""书签管理器 界面主题：浅色 / 暗色双调色板 + 全局样式表。

只负责"长相"，不含业务逻辑。用法：
    from ui.theme import set_theme, tokens, stylesheet, C
    C = tokens("dark")            # 取暗色调色板
    app.setStyleSheet(stylesheet(C))
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Palette:
    """一套配色令牌。"""

    name: str
    dark: bool

    BG: str              # 窗口底色
    SURFACE: str         # 卡片
    SURFACE_ALT: str     # 次级面板 / 表头
    ELEVATED: str        # 标题栏 / 悬浮面
    BORDER: str
    BORDER_STRONG: str

    TEXT: str
    TEXT_SUB: str
    TEXT_MUTED: str

    ACCENT: str
    ACCENT_HOVER: str
    ACCENT_SOFT: str
    ACCENT_BORDER: str

    OK: str
    OK_SOFT: str
    WARN: str
    WARN_SOFT: str
    WARN_TEXT: str
    WARN_BORDER: str
    ERR: str
    ERR_SOFT: str
    ERR_BORDER: str

    HOVER: str
    PRESSED: str
    SELECT: str

    BADGE_OK_TEXT: str
    BADGE_OK_BORDER: str

    SCROLL: str
    SCROLL_HOVER: str
    TOOLTIP_BG: str
    TOOLTIP_TEXT: str
    LINK: str = "#2f6bff"
    DANGER_TEXT_ON_SOLID: str = "#ffffff"
    RADIO_CHECK_TEXT: str = "#ffffff"
    TITLEBAR: str = ""
    TITLEBAR_TEXT: str = ""


LIGHT = Palette(
    name="light", dark=False,
    BG="#eef1f7", SURFACE="#ffffff", SURFACE_ALT="#f7f9fc", ELEVATED="#ffffff",
    BORDER="#e2e7f0", BORDER_STRONG="#cfd7e6",
    TEXT="#232a38", TEXT_SUB="#5c6679", TEXT_MUTED="#93a0b5",
    ACCENT="#2f6bff", ACCENT_HOVER="#1e59ee", ACCENT_SOFT="#e8efff", ACCENT_BORDER="#c3d5ff",
    OK="#12b76a", OK_SOFT="#e6f8ef",
    WARN="#f79009", WARN_SOFT="#fff5e6", WARN_TEXT="#b54708", WARN_BORDER="#fddcab",
    ERR="#f04438", ERR_SOFT="#fdecea", ERR_BORDER="#f7c3bf",
    HOVER="#f2f5fb", PRESSED="#e6ecf8", SELECT="#e8efff",
    BADGE_OK_TEXT="#067647", BADGE_OK_BORDER="#b7e6cd",
    SCROLL="#c8d2e4", SCROLL_HOVER="#adbace",
    TOOLTIP_BG="#2b3242", TOOLTIP_TEXT="#ffffff",
    TITLEBAR="#e9f0ff", TITLEBAR_TEXT="#232a38",
)

DARK = Palette(
    name="dark", dark=True,
    BG="#12151c", SURFACE="#1b202b", SURFACE_ALT="#232937", ELEVATED="#171b24",
    BORDER="#2b3243", BORDER_STRONG="#3b455c",
    TEXT="#e6ebf5", TEXT_SUB="#a3aec4", TEXT_MUTED="#6e7a92",
    ACCENT="#5b8cff", ACCENT_HOVER="#739cff", ACCENT_SOFT="#1d2942", ACCENT_BORDER="#33507f",
    OK="#3ddc97", OK_SOFT="#14301f",
    WARN="#f7b955", WARN_SOFT="#33280f", WARN_TEXT="#f7c774", WARN_BORDER="#5a4517",
    ERR="#ff6b6b", ERR_SOFT="#3a1d1d", ERR_BORDER="#6b2c2c",
    HOVER="#232a38", PRESSED="#2b3346", SELECT="#243352",
    BADGE_OK_TEXT="#5fe0a8", BADGE_OK_BORDER="#1f4a37",
    SCROLL="#3a4256", SCROLL_HOVER="#4b5570",
    TOOLTIP_BG="#2b3346", TOOLTIP_TEXT="#e6ebf5",
    LINK="#7ea6ff",
    TITLEBAR="#182338", TITLEBAR_TEXT="#e6ebf5",
)

PALETTES = {"light": LIGHT, "dark": DARK}

# 当前主题名（默认浅色，运行时可通过 set_theme 切换）
_active = "light"
# 是否跟随系统深色/浅色（由 set_theme("system") 开启）
_follow_system = False


def system_theme() -> str:
    """读取 Windows 的“应用深色模式”设置，返回 "light" 或 "dark"。

    非 Windows 或读取失败时回退浅色，避免影响启动。
    """
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if value else "dark"
        except OSError:
            pass
    return "light"


def is_following_system() -> bool:
    """当前是否处于“跟随系统主题”模式。"""
    return _follow_system


def refresh_system_theme() -> bool:
    """若跟随系统且系统主题发生变化，更新当前主题并返回 True。"""
    global _active
    if not _follow_system:
        return False
    new = system_theme()
    if new != _active:
        _active = new
        return True
    return False


def set_theme(name: str) -> Palette:
    """切换当前主题，返回对应调色板。

    name 可为 "light" / "dark" / "system"（"auto" 同 "system"）。
    "system" 会读取 Windows 深色/浅色设置，并在之后由调用方轮询变化。
    """
    global _active, _follow_system
    if name in ("system", "auto"):
        _follow_system = True
        _active = system_theme()
    else:
        _follow_system = False
        _active = name if name in PALETTES else "light"
    return PALETTES[_active]


def tokens(name: str | None = None) -> Palette:
    """取调色板；不传则取当前主题。"""
    return PALETTES[name or _active]


# 兼容旧引用：C 始终指向当前主题
class _CurrentProxy:
    def __getattr__(self, item: str) -> str:
        return getattr(PALETTES[_active], item)


C = _CurrentProxy()

FONT_STACK = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif'
MONO_STACK = '"Cascadia Mono", "Consolas", "Microsoft YaHei UI", monospace'

# 单选 / 复选控件的图形资源（SVG 由 tools/make_controls.py 生成）
CONTROLS_DIR = Path(__file__).resolve().parent.parent / "assets" / "controls"


def _ctrl(theme: str, kind: str, state: str) -> str:
    """返回控件图形的 QSS url()，文件不存在则返回空（回退到纯 QSS 画法）。"""
    path = CONTROLS_DIR / f"{theme}-{kind}-{state}.svg"
    if not path.exists():
        return ""
    return f"url('{path.as_posix()}')"


def stylesheet(pal: Palette | None = None) -> str:
    """生成全局 QSS。"""
    p = pal or PALETTES[_active]
    # 折叠/展开三角：优先用预生成 SVG，保证在 Windows / Fusion 等样式下都稳定显示，
    # 且可点击（Qt 的 branch 子控件天然响应点击切换展开状态）。
    branch_open = _ctrl(p.name, "branch", "open")
    branch_closed = _ctrl(p.name, "branch", "closed")
    if branch_open and branch_closed:
        branch_rules = f"""
QTreeWidget::branch:has-children:closed {{ image: {branch_closed}; }}
QTreeWidget::branch:has-children:open {{ image: {branch_open}; }}
QTreeWidget::branch:has-children:closed:hover {{ image: {branch_closed}; }}
QTreeWidget::branch:has-children:open:hover {{ image: {branch_open}; }}
"""
    else:
        branch_rules = ""

    # 下拉框展开指示：用真实 SVG 向下三角（CSS 边框拼三角在 Qt 中常退化为方块）
    combo_down = _ctrl(p.name, "combo", "down")
    if combo_down:
        combo_arrow_rules = f"""
QComboBox::down-arrow {{
    image: {combo_down};
    width: 10px;
    height: 10px;
    margin-right: 8px;
}}
QComboBox::down-arrow:on {{
    image: {combo_down};
}}
"""
    else:
        combo_arrow_rules = f"""
QComboBox::down-arrow {{
    image: none;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.TEXT_SUB};
    margin-right: 8px;
}}
"""
    return f"""
* {{
    font-family: {FONT_STACK};
    font-size: 13px;
    color: {p.TEXT};
}}
QWidget#Root {{
    background: {p.BG};
}}
QToolTip {{
    background: {p.TOOLTIP_BG};
    color: {p.TOOLTIP_TEXT};
    border: 1px solid {p.BORDER_STRONG};
    padding: 6px 9px;
    border-radius: 6px;
}}

/* ---------------- 自定义标题栏 ---------------- */
QFrame#TitleBar {{
    background: {p.TITLEBAR or p.ELEVATED};
    border-bottom: 1px solid {p.BORDER};
}}
QLabel#AppTitle {{
    font-size: 15px;
    font-weight: 600;
    color: {p.TITLEBAR_TEXT or p.TEXT};
}}
QLabel#AppSubtitle {{
    font-size: 12px;
    color: {p.TEXT_MUTED};
}}
QLabel#Logo {{
    background: {p.ACCENT};
    color: {p.RADIO_CHECK_TEXT};
    font-size: 16px;
    font-weight: 700;
    border-radius: 9px;
}}
QToolButton#WinBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    font-size: 14px;
    color: {p.TEXT_SUB};
    padding: 0px;
}}
QToolButton#WinBtn:hover {{
    background: {p.HOVER};
    color: {p.TEXT};
}}
QToolButton#WinBtn:checked {{
    background: {p.ACCENT_SOFT};
    color: {p.ACCENT};
    border: 1px solid {p.ACCENT_BORDER};
}}
QToolButton#WinBtnClose:hover {{
    background: {p.ERR};
    color: {p.RADIO_CHECK_TEXT};
}}
QToolButton#TitleIconBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    color: {p.TEXT_SUB};
    font-size: 13px;
    padding: 0px;
}}
QToolButton#TitleIconBtn:hover {{
    background: {p.HOVER};
    color: {p.ACCENT};
}}

/* ---------------- 菜单栏 ---------------- */
QMenuBar {{
    background: {p.ELEVATED};
    border-bottom: 1px solid {p.BORDER};
    padding: 2px 6px;
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 11px;
    border-radius: 6px;
    color: {p.TEXT_SUB};
}}
QMenuBar::item:selected {{
    background: {p.ACCENT_SOFT};
    color: {p.ACCENT};
}}
QMenu {{
    background: {p.SURFACE};
    border: 1px solid {p.BORDER_STRONG};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 26px 7px 14px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {p.ACCENT_SOFT};
    color: {p.ACCENT};
}}
QMenu::separator {{
    height: 1px;
    background: {p.BORDER};
    margin: 5px 8px;
}}

/* ---------------- 卡片 ---------------- */
QFrame#Card {{
    background: {p.SURFACE};
    border: 1px solid {p.BORDER};
    border-radius: 12px;
}}
QFrame#HeaderBar {{
    background: {p.SURFACE};
    border-bottom: 1px solid {p.BORDER};
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
}}
QLabel#CardTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {p.TEXT};
}}
QLabel#CardHint {{
    font-size: 12px;
    color: {p.TEXT_MUTED};
}}
QFrame#Card QFrame#Card,
QFrame#Card QLabel,
QFrame#Card QRadioButton,
QFrame#Card QCheckBox {{
    background: transparent;
}}
QFrame#Divider {{
    background: {p.BORDER};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QFrame#VDivider {{
    background: {p.BORDER};
    max-width: 1px;
    min-width: 1px;
    border: none;
}}

/* ---------------- 按钮 ---------------- */
QPushButton {{
    background: {p.SURFACE};
    border: 1px solid {p.BORDER_STRONG};
    border-radius: 8px;
    padding: 6px 13px;
    color: {p.TEXT};
    min-height: 20px;
}}
QPushButton:hover {{
    background: {p.HOVER};
    border-color: {p.ACCENT_BORDER};
}}
QPushButton:pressed {{
    background: {p.PRESSED};
}}
QPushButton:disabled {{
    color: {p.TEXT_MUTED};
    background: {p.SURFACE_ALT};
    border-color: {p.BORDER};
}}
QPushButton#Primary {{
    background: {p.ACCENT};
    border: 1px solid {p.ACCENT};
    color: {p.RADIO_CHECK_TEXT};
    font-weight: 600;
}}
QPushButton#Primary:hover {{
    background: {p.ACCENT_HOVER};
    border-color: {p.ACCENT_HOVER};
}}
QPushButton#Primary:disabled {{
    background: {p.ACCENT_SOFT};
    border-color: {p.ACCENT_BORDER};
    color: {p.TEXT_MUTED};
}}
QPushButton#Danger {{
    background: {p.SURFACE};
    border: 1px solid {p.ERR_BORDER};
    color: {p.ERR};
    font-weight: 600;
}}
QPushButton#Danger:hover {{
    background: {p.ERR_SOFT};
    border-color: {p.ERR};
}}
QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {p.TEXT_SUB};
    padding: 5px 9px;
}}
QPushButton#Ghost:hover {{
    background: {p.HOVER};
    color: {p.ACCENT};
}}
QPushButton#Mini {{
    padding: 4px 9px;
    font-size: 12px;
    border-radius: 7px;
}}
QPushButton#Mini:checked {{
    background: {p.ACCENT_SOFT};
    border-color: {p.ACCENT_BORDER};
    color: {p.ACCENT};
    font-weight: 600;
}}
QPushButton#LinkBtn {{
    background: transparent;
    border: none;
    color: {p.ACCENT};
    padding: 2px 4px;
    text-align: left;
}}
QPushButton#LinkBtn:hover {{
    text-decoration: underline;
}}

/* ---------------- 输入控件 ---------------- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background: {p.SURFACE_ALT};
    border: 1px solid {p.BORDER_STRONG};
    border-radius: 8px;
    padding: 5px 9px;
    min-height: 18px;
    selection-background-color: {p.ACCENT};
    selection-color: {p.RADIO_CHECK_TEXT};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {p.ACCENT};
}}
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled, QComboBox:disabled {{
    background: {p.SURFACE};
    color: {p.TEXT_MUTED};
    border-color: {p.BORDER};
}}
QLineEdit#Search {{
    padding-left: 12px;
    border-radius: 9px;
}}
QComboBox#FilterCombo {{
    padding: 3px 8px;
    font-size: 12px;
    border-radius: 7px;
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
{combo_arrow_rules}
QComboBox QAbstractItemView {{
    background: {p.SURFACE};
    border: 1px solid {p.BORDER_STRONG};
    border-radius: 8px;
    padding: 4px;
    outline: none;
    selection-background-color: {p.ACCENT_SOFT};
    selection-color: {p.ACCENT};
}}

/* ---------------- 单选 / 复选 ---------------- */
QRadioButton, QCheckBox {{
    spacing: 8px;
    padding: 3px 0px;
    color: {p.TEXT};
}}
QRadioButton::indicator, QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: none;
    background: transparent;
    image: {_ctrl(p.name, "radio", "off")};
}}
QRadioButton::indicator:hover {{
    image: {_ctrl(p.name, "radio", "off-hover")};
}}
QRadioButton::indicator:checked {{
    image: {_ctrl(p.name, "radio", "on")};
}}
QRadioButton::indicator:checked:hover {{
    image: {_ctrl(p.name, "radio", "on-hover")};
}}
QRadioButton::indicator:disabled {{
    image: {_ctrl(p.name, "radio", "disabled")};
}}
QRadioButton::indicator:checked:disabled {{
    image: {_ctrl(p.name, "radio", "disabled-on")};
}}
QCheckBox::indicator {{
    image: {_ctrl(p.name, "check", "off")};
}}
QCheckBox::indicator:hover {{
    image: {_ctrl(p.name, "check", "off-hover")};
}}
QCheckBox::indicator:checked {{
    image: {_ctrl(p.name, "check", "on")};
}}
QCheckBox::indicator:checked:hover {{
    image: {_ctrl(p.name, "check", "on-hover")};
}}
QCheckBox::indicator:disabled {{
    image: {_ctrl(p.name, "check", "disabled")};
}}
QCheckBox::indicator:checked:disabled {{
    image: {_ctrl(p.name, "check", "disabled-on")};
}}

/* ---------------- 浏览器列表 ---------------- */
QListWidget#BrowserList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 2px;
}}
QListWidget#BrowserList::item {{
    border: 1px solid transparent;
    border-radius: 10px;
    margin: 2px 1px;
    padding: 2px;
}}
QListWidget#BrowserList::item:hover {{
    background: {p.HOVER};
}}
QListWidget#BrowserList::item:selected {{
    background: {p.ACCENT_SOFT};
    border: 1px solid {p.ACCENT_BORDER};
}}

/* ---------------- 书签树 ---------------- */
QTreeWidget, QTreeView {{
    background: {p.SURFACE};
    border: 1px solid {p.BORDER};
    border-radius: 10px;
    outline: none;
    alternate-background-color: {p.SURFACE_ALT};
}}
QTreeWidget::item, QTreeView::item {{
    height: 27px;
    border: none;
}}
QTreeWidget::item:hover, QTreeView::item:hover {{
    background: {p.HOVER};
}}
QTreeWidget::item:selected, QTreeView::item:selected {{
    background: {p.SELECT};
    color: {p.TEXT};
}}
QHeaderView::section {{
    background: {p.SURFACE_ALT};
    color: {p.TEXT_SUB};
    border: none;
    border-bottom: 1px solid {p.BORDER};
    border-right: 1px solid {p.BORDER};
    padding: 7px 9px;
    font-weight: 600;
}}
QHeaderView::section:last {{
    border-right: none;
}}
QTreeWidget::branch {{
    background: transparent;
}}
{branch_rules}

/* ---------------- 表格 ---------------- */
QTableWidget {{
    background: {p.SURFACE};
    border: 1px solid {p.BORDER};
    border-radius: 10px;
    gridline-color: {p.BORDER};
    outline: none;
}}
QTableWidget::item:selected {{
    background: {p.SELECT};
    color: {p.TEXT};
}}

/* ---------------- 滚动条 ---------------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.SCROLL};
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.SCROLL_HOVER};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p.SCROLL};
    border-radius: 5px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p.SCROLL_HOVER};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0px;
    width: 0px;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}

/* ---------------- 日志面板 ---------------- */
QPlainTextEdit#LogView {{
    background: {p.SURFACE_ALT};
    border: none;
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
    font-family: {MONO_STACK};
    font-size: 12px;
    padding: 6px 10px;
}}

/* ---------------- 分隔条 ---------------- */
QSplitter::handle {{
    background: transparent;
}}
QSplitter::handle:horizontal {{
    width: 8px;
}}
QSplitter::handle:vertical {{
    height: 8px;
}}

/* ---------------- 状态栏 ---------------- */
QFrame#StatusBar {{
    background: {p.ELEVATED};
    border-top: 1px solid {p.BORDER};
}}
QLabel#StatusText {{
    color: {p.TEXT_SUB};
    font-size: 12px;
}}
QLabel#StatusMuted {{
    color: {p.TEXT_MUTED};
    font-size: 12px;
}}
QProgressBar {{
    background: {p.SURFACE_ALT};
    border: 1px solid {p.BORDER};
    border-radius: 6px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {p.ACCENT};
    border-radius: 5px;
}}

/* ---------------- 徽标 ---------------- */
QLabel#Badge {{
    background: {p.ACCENT_SOFT};
    color: {p.ACCENT};
    border: 1px solid {p.ACCENT_BORDER};
    border-radius: 9px;
    padding: 1px 8px;
    font-size: 11px;
}}
QLabel#BadgeWarn {{
    background: {p.WARN_SOFT};
    color: {p.WARN_TEXT};
    border: 1px solid {p.WARN_BORDER};
    border-radius: 9px;
    padding: 1px 8px;
    font-size: 11px;
}}
QLabel#BadgeOk {{
    background: {p.OK_SOFT};
    color: {p.BADGE_OK_TEXT};
    border: 1px solid {p.BADGE_OK_BORDER};
    border-radius: 9px;
    padding: 1px 8px;
    font-size: 11px;
}}

/* ---------------- 对话框 ---------------- */
QDialog {{
    background: {p.BG};
}}
QCheckBox#TreeCheck {{
    padding: 2px 0px;
}}
"""
