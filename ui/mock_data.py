# -*- coding: utf-8 -*-
"""示例数据（阶段一：仅用于界面原型预览，功能实现后由真实扫描替换）。"""
from __future__ import annotations


# --------------------------------------------------------------------------
# 浏览器列表
# --------------------------------------------------------------------------
BROWSERS = [
    {
        "key": "chrome",
        "short": "C",
        "name": "Google Chrome",
        "version": "131.0.6778.86",
        "count": 1286,
        "folders": 42,
        "path": r"C:\Users\Cedar\AppData\Local\Google\Chrome\User Data\Default\Bookmarks",
        "drive": "系统盘",
        "color": "#4285F4",
        "encrypted": False,
    },
    {
        "key": "edge",
        "short": "E",
        "name": "Microsoft Edge",
        "version": "131.0.2903.70",
        "count": 743,
        "folders": 27,
        "path": r"C:\Users\Cedar\AppData\Local\Microsoft\Edge\User Data\Default\Bookmarks",
        "drive": "系统盘",
        "color": "#0F9D58",
        "encrypted": False,
    },
    {
        "key": "firefox",
        "short": "F",
        "name": "Mozilla Firefox",
        "version": "133.0.3",
        "count": 512,
        "folders": 19,
        "path": r"C:\Users\Cedar\AppData\Roaming\Mozilla\Firefox\Profiles\k9x2qm3d.default-release\places.sqlite",
        "drive": "系统盘",
        "color": "#FF7139",
        "encrypted": False,
    },
    {
        "key": "qq",
        "short": "Q",
        "name": "QQ 浏览器",
        "version": "12.6 (4588)",
        "count": 964,
        "folders": 33,
        "path": r"D:\Program Files\Tencent\QQBrowser\User Data\Default\Bookmarks",
        "drive": "非系统盘 (D:)",
        "color": "#1D8CF8",
        "encrypted": True,
    },
    {
        "key": "sogou",
        "short": "S",
        "name": "搜狗高速浏览器",
        "version": "11.0.5.31000",
        "count": 618,
        "folders": 21,
        "path": r"D:\SogouExplorer\SogouExplorer\User Data\Default\Bookmarks",
        "drive": "非系统盘 (D:)",
        "color": "#FF6A00",
        "encrypted": True,
    },
    {
        "key": "360",
        "short": "3",
        "name": "360 安全浏览器",
        "version": "16.0.1081.64",
        "count": 337,
        "folders": 12,
        "path": r"E:\360Chrome\Chrome\User Data\Default\Bookmarks",
        "drive": "非系统盘 (E:)",
        "color": "#22C55E",
        "encrypted": True,
    },
    {
        "key": "brave",
        "short": "B",
        "name": "Brave",
        "version": "1.73.91",
        "count": 96,
        "folders": 6,
        "path": r"C:\Users\Cedar\AppData\Local\BraveSoftware\Brave-Browser\User Data\Default\Bookmarks",
        "drive": "系统盘",
        "color": "#FB542B",
        "encrypted": False,
    },
    {
        "key": "html",
        "short": "H",
        "name": "HTML 书签文件",
        "version": "源文件",
        "count": 214,
        "folders": 9,
        "path": r"E:\备份\bookmarks_2026-02-14.html",
        "drive": "本地文件",
        "color": "#8B5CF6",
        "encrypted": False,
    },
]


# --------------------------------------------------------------------------
# 书签树：(类型, 名称, 地址, 添加时间)
# --------------------------------------------------------------------------
BOOKMARKS = [
    ("folder", "书签栏", "", ""),
    ("site", "知乎 - 有问题，就会有答案", "https://www.zhihu.com/", "2026-01-08 21:14"),
    ("site", "GitHub · Build software better", "https://github.com/", "2026-01-08 21:14"),
    ("site", "哔哩哔哩 (゜-゜)つロ 干杯~", "https://www.bilibili.com/", "2026-01-11 09:32"),
    ("site", "DeepSeek 深度求索", "https://www.deepseek.com/", "2026-02-02 15:47"),
    ("folder", "技术文档", "", ""),
    ("site", "Python 3.13 官方文档 — 中文", "https://docs.python.org/zh-cn/3/", "2025-12-19 10:05"),
    ("site", "Qt for Python (PySide6) 文档", "https://doc.qt.io/qtforpython-6/", "2025-12-19 10:07"),
    ("site", "MDN Web Docs", "https://developer.mozilla.org/zh-CN/", "2026-01-03 16:20"),
    ("site", "SQLite 官方文档", "https://www.sqlite.org/docs.html", "2026-01-03 16:24"),
    ("site", "Chromium 书签 JSON 结构说明", "https://chromium.googlesource.com/chromium/src/+/main/docs/", "2026-01-21 11:41"),
    ("folder", "学习资料", "", ""),
    ("site", "Coursera | 在线课程", "https://www.coursera.org/", "2025-11-27 20:11"),
    ("site", "中国大学 MOOC", "https://www.icourse163.org/", "2025-11-27 20:13"),
    ("site", "arXiv.org e-Print archive", "https://arxiv.org/", "2026-01-15 22:02"),
    ("site", "已失效的旧版教程页", "https://old.example.com/legacy/bookmark-tutorial-2019", "2019-05-06 08:45"),
    ("folder", "常用工具", "", ""),
    ("site", "ProcessOn 在线作图", "https://www.processon.com/", "2026-01-29 14:08"),
    ("site", "TinyPNG 图片压缩", "https://tinypng.com/", "2026-01-29 14:09"),
    ("site", "JSON 在线格式化", "https://www.json.cn/", "2026-02-05 09:18"),
    ("site", "菜鸟教程 - 学的不仅是技术", "https://www.runoob.com/", "2026-02-05 09:22"),
    ("folder", "待整理（来自 HTML 导入）", "", ""),
    ("site", "V2EX 创意工作者社区", "https://www.v2ex.com/", "2026-02-14 10:30"),
    ("site", "少数派 - 高效工作，品质生活", "https://sspai.com/", "2026-02-14 10:31"),
    ("site", "小众软件", "https://www.appinn.com/", "2026-02-14 10:33"),
]


# --------------------------------------------------------------------------
# 日志区初始内容
# --------------------------------------------------------------------------
INITIAL_LOG = [
    ("info", "书签管理器 v0.1 已启动，界面为预览模式（示例数据）"),
    ("success", "扫描完成：发现 7 个浏览器 + 1 个 HTML 书签文件，共 4770 条书签"),
    ("info", r"搜狗高速浏览器 位于非系统盘 D:\SogouExplorer，已自动识别并加入列表"),
    ("warn", "QQ 浏览器 / 搜狗浏览器 / 360 浏览器 的书签为加密存储，将在读取时自动解密"),
    ("info", "已自动备份 Microsoft Edge 书签 → 备份/Edge_2026-02-14_21-08-33.json"),
]
