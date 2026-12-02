# -*- coding: utf-8 -*-
"""生成程序图标 assets/app.ico（蓝底圆角 + "签"字，与界面 Logo 一致）。

只依赖 QPainter 渲染 PNG，ICO 容器用纯 Python 手写（内嵌 PNG，Vista+ 支持），
避免 QIcon/QBuffer 在部分环境下不稳的问题。

用法: python tools/make_icon.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))

from PyQt6.QtCore import QRectF, Qt                      # noqa: E402
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication                 # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)
ACCENT = "#2f6bff"


def render(size: int) -> QPixmap:
    """画一枚图标：圆角蓝底 + 白色书签飘带 + "签"字。"""
    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    radius = size * 0.22
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawPath(path)

    big = size >= 48
    if big:                                  # 小尺寸下飘带会糊，直接不画
        x, w = size * 0.73, size * 0.13
        top, bottom = size * 0.13, size * 0.36
        band = QPainterPath()
        band.moveTo(x, top)
        band.lineTo(x + w, top)
        band.lineTo(x + w, bottom)
        band.lineTo(x + w / 2, bottom - size * 0.075)
        band.lineTo(x, bottom)
        band.closeSubpath()
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawPath(band)

    p.setPen(QColor("#ffffff"))
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(int(size * (0.50 if big else 0.66)))
    font.setBold(True)
    p.setFont(font)
    # 大字居左偏下，给右上角的飘带留位置
    text_rect = QRectF(-size * 0.05 if big else 0.0,
                       size * 0.07 if big else 0.0,
                       size * (0.80 if big else 1.0), size)
    p.drawText(text_rect, int(Qt.AlignmentFlag.AlignCenter), "签")
    p.end()
    return pix


def write_ico(path: Path, payloads: list[tuple[int, bytes]]) -> None:
    """手写 ICO 容器：目录项 + 内嵌 PNG 数据。"""
    header = struct.pack("<HHH", 0, 1, len(payloads))
    offset = 6 + 16 * len(payloads)
    entries = b""
    for size, data in payloads:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(path, "wb") as fh:
        fh.write(header)
        fh.write(entries)
        for _size, data in payloads:
            fh.write(data)


def main() -> int:
    app = QApplication(sys.argv[:1])         # noqa: F841 - QPixmap 需要 GUI 应用实例
    out_dir = ROOT / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)

    payloads: list[tuple[int, bytes]] = []
    for size in SIZES:
        pix = render(size)
        png = out_dir / f"icon_{size}.png"
        if not pix.save(str(png), "PNG"):
            print(f"保存失败: {png}")
            return 1
        payloads.append((size, png.read_bytes()))
        print(f"  已渲染 {size}x{size}")

    ico = out_dir / "app.ico"
    write_ico(ico, payloads)
    print(f"已写出 {ico}（{ico.stat().st_size / 1024:.1f} KB，"
          f"{len(payloads)} 个尺寸）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
