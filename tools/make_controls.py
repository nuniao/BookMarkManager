# -*- coding: utf-8 -*-
"""生成单选 / 复选控件的图形资源（SVG），供 QSS 的 image 引用。

QSS 只能画边框和背景，画不出精致的选中标记（对勾、圆点阴影），
因此这里预生成一套 SVG：浅色 / 暗色各一组，四种状态各一个文件。

用法: python tools/make_controls.py
产物: assets/controls/<theme>-<radio|check>-<state>.svg
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "controls"

# 每套主题的取色：(外框, 外框悬停, 填充, 白/底色, 标记色)
THEMES = {
    "light": {
        "border": "#c3cddd",
        "border_hover": "#2f6bff",
        "surface": "#ffffff",
        "surface_disabled": "#f3f5f9",
        "border_disabled": "#dde3ec",
        "accent": "#2f6bff",
        "accent_hover": "#1e59ee",
        "mark": "#ffffff",
    },
    "dark": {
        "border": "#4a5670",
        "border_hover": "#7ea6ff",
        "surface": "#232937",
        "surface_disabled": "#1f242f",
        "border_disabled": "#333b4d",
        "accent": "#5b8cff",
        "accent_hover": "#739cff",
        "mark": "#ffffff",
    },
}

RADIO_TPL = """<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18">
  <circle cx="9" cy="9" r="7.6" fill="{surface}" stroke="{border}" stroke-width="1.4"/>
{mark}</svg>
"""

CHECK_TPL = """<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18">
  <rect x="1.4" y="1.4" width="15.2" height="15.2" rx="4.2"
        fill="{surface}" stroke="{border}" stroke-width="1.4"/>
{mark}</svg>
"""

CHECK_MARK = ('  <path d="M5.1 9.3 L7.7 11.9 L12.9 6.4" fill="none" stroke="{mark}"'
              ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
RADIO_DOT = '  <circle cx="9" cy="9" r="3.3" fill="{mark}"/>'


def build(theme: str, pal: dict) -> list[tuple[str, str]]:
    """返回 [(文件名, SVG 内容)]。"""
    a = pal["accent"]
    ah = pal["accent_hover"]
    files: list[tuple[str, str]] = []

    # ---- 单选 ----
    files.append((f"{theme}-radio-off.svg", RADIO_TPL.format(
        surface=pal["surface"], border=pal["border"], mark="")))
    files.append((f"{theme}-radio-off-hover.svg", RADIO_TPL.format(
        surface=pal["surface"], border=pal["border_hover"], mark="")))
    files.append((f"{theme}-radio-on.svg", RADIO_TPL.format(
        surface=pal["surface"], border=a, mark=RADIO_DOT.format(mark=a))))
    files.append((f"{theme}-radio-on-hover.svg", RADIO_TPL.format(
        surface=pal["surface"], border=ah, mark=RADIO_DOT.format(mark=ah))))
    files.append((f"{theme}-radio-disabled.svg", RADIO_TPL.format(
        surface=pal["surface_disabled"], border=pal["border_disabled"], mark="")))
    files.append((f"{theme}-radio-disabled-on.svg", RADIO_TPL.format(
        surface=pal["surface_disabled"], border=pal["border_disabled"],
        mark=RADIO_DOT.format(mark=pal["border_disabled"]))))

    # ---- 复选 ----
    files.append((f"{theme}-check-off.svg", CHECK_TPL.format(
        surface=pal["surface"], border=pal["border"], mark="")))
    files.append((f"{theme}-check-off-hover.svg", CHECK_TPL.format(
        surface=pal["surface"], border=pal["border_hover"], mark="")))
    files.append((f"{theme}-check-on.svg", CHECK_TPL.format(
        surface=a, border=a, mark=CHECK_MARK.format(mark=pal["mark"]))))
    files.append((f"{theme}-check-on-hover.svg", CHECK_TPL.format(
        surface=ah, border=ah, mark=CHECK_MARK.format(mark=pal["mark"]))))
    files.append((f"{theme}-check-disabled.svg", CHECK_TPL.format(
        surface=pal["surface_disabled"], border=pal["border_disabled"], mark="")))
    files.append((f"{theme}-check-disabled-on.svg", CHECK_TPL.format(
        surface=pal["border_disabled"], border=pal["border_disabled"],
        mark=CHECK_MARK.format(mark=pal["surface_disabled"]))))
    return files


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    count = 0
    for theme, pal in THEMES.items():
        for name, svg in build(theme, pal):
            (OUT / name).write_text(svg, encoding="utf-8")
            count += 1
    print(f"已生成 {count} 个控件图形 -> {OUT}")
    for path in sorted(OUT.glob("*.svg")):
        print(f"  {path.name}  {path.stat().st_size} 字节")
    return 0


if __name__ == "__main__":
    sys.exit(main())
