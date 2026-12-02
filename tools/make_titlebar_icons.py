# -*- coding: utf-8 -*-
"""生成标题栏按钮图标（SVG）。

原来用 Unicode 字符（⟳ ⇩ ⇧ ⛨）拼图标，系统字体把它们画得又细又糊。
这里统一改成描边式矢量图标，颜色可配（默认与界面图标按钮同色）。

用法: python tools/make_titlebar_icons.py
产物: assets/icons/<name>-<状态>.svg
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icons"

NORMAL = "#5c6679"      # 与界面 --text-sub 一致
HOVER = "#2f6bff"       # 与强调色一致

# 每个图标：一条或多条 SVG 元素（不含 <svg> 外壳）
SHAPES = {
    # 重新扫描：圆环 + 顺时针箭头
    "scan": """
  <path d="M14.3 9A5.3 5.3 0 1 1 12.6 5.1" fill="none" stroke="{c}" stroke-width="1.7"
        stroke-linecap="round"/>
  <path d="M13.1 1.6 L13.1 5.6 L9.2 5.2 Z" fill="{c}"/>""",
    # 从 HTML 导入：托盘 + 向下箭头
    "import": """
  <path d="M9 2.4 V10.2" fill="none" stroke="{c}" stroke-width="1.7"
        stroke-linecap="round"/>
  <path d="M5.5 7.2 L9 10.7 L12.5 7.2 Z" fill="{c}"/>
  <path d="M3 12.2 V13.6 A2 2 0 0 0 5 15.6 H13 A2 2 0 0 0 15 13.6 V12.2"
        fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>""",
    # 导出 HTML：托盘 + 向上箭头
    "export": """
  <path d="M9 10.6 V2.8" fill="none" stroke="{c}" stroke-width="1.7"
        stroke-linecap="round"/>
  <path d="M5.5 5.8 L9 2.3 L12.5 5.8 Z" fill="{c}"/>
  <path d="M3 12.2 V13.6 A2 2 0 0 0 5 15.6 H13 A2 2 0 0 0 15 13.6 V12.2"
        fill="none" stroke="{c}" stroke-width="1.7" stroke-linecap="round"/>""",
    # 备份与恢复：带指针的盾牌
    "backup": """
  <path d="M9 2.3 L14.6 4.6 V9 C14.6 12.3 12.1 14.6 9 15.8 C5.9 14.6 3.4 12.3 3.4 9
           V4.6 Z" fill="none" stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>
  <path d="M6.4 9.1 L8.2 10.9 L11.7 6.6" fill="none" stroke="{c}" stroke-width="1.7"
        stroke-linecap="round" stroke-linejoin="round"/>""",
    # 置顶：图钉
    "pin": """
  <path d="M6.3 2.2 H11.7 V5.1 L13.6 7.1 V8.9 H4.4 V7.1 L6.3 5.1 Z"
        fill="none" stroke="{c}" stroke-width="1.5" stroke-linejoin="round"/>
  <path d="M9 8.9 V15.4" fill="none" stroke="{c}" stroke-width="1.7"
        stroke-linecap="round"/>""",
    # 主题：月亮
    "moon": """
  <path d="M11.4 2.6 A6.4 6.4 0 1 0 15.3 11.5 A5.1 5.1 0 0 1 11.4 2.6 Z"
        fill="none" stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>""",
    # 主题：太阳
    "sun": """
  <circle cx="9" cy="9" r="3.5" fill="none" stroke="{c}" stroke-width="1.6"/>
  <g stroke="{c}" stroke-width="1.6" stroke-linecap="round">
    <path d="M9 1.6 V3.2"/><path d="M9 14.8 V16.4"/>
    <path d="M1.6 9 H3.2"/><path d="M14.8 9 H16.4"/>
    <path d="M3.8 3.8 L4.9 4.9"/><path d="M13.1 13.1 L14.2 14.2"/>
    <path d="M14.2 3.8 L13.1 4.9"/><path d="M4.9 13.1 L3.8 14.2"/>
  </g>""",
    # 新增：加号
    "add": """
  <path d="M9 3.4 V14.6" fill="none" stroke="{c}" stroke-width="1.9"
        stroke-linecap="round"/>
  <path d="M3.4 9 H14.6" fill="none" stroke="{c}" stroke-width="1.9"
        stroke-linecap="round"/>""",
}


def svg(shape: str, color: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" '
            'viewBox="0 0 18 18">\n' + SHAPES[shape].format(c=color).strip() + "\n</svg>\n")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    count = 0
    for name in SHAPES:
        for state, color in (("normal", NORMAL), ("hover", HOVER)):
            path = OUT / f"{name}-{state}.svg"
            path.write_text(svg(name, color), encoding="utf-8")
            count += 1
    print(f"已生成 {count} 个标题栏图标 -> {OUT}")
    for path in sorted(OUT.glob("*.svg")):
        print(f"  {path.name}  {path.stat().st_size} 字节")
    return 0


if __name__ == "__main__":
    sys.exit(main())
