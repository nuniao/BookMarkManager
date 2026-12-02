# -*- coding: utf-8 -*-
"""生成 README 用的界面截图。

全部基于 ``main.py --demo`` 的合成数据：不枚举注册表、不打开任何书签文件，
因此产物可以安全公开——截图里不会出现用户的真实书签或本机路径。

用法：
    python tools/make_shots.py            # 生成 docs/screenshots/*.png
    python tools/make_shots.py --check     # 只检查产物是否齐全（不重新生成）
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"

# (文件名, 主题, 尺寸) —— 主界面截图的三种典型形态
SHOTS: tuple[tuple[str, str, tuple[int, int]], ...] = (
    ("main-light.png", "light", (1500, 1080)),
    ("main-dark.png", "dark", (1500, 1080)),
    ("main-compact.png", "light", (1200, 880)),
)

DIALOG_SHOT = ("global-search.png", "light")


def _run(cmd: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=180)


def generate() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "libs")
    env["QT_QPA_PLATFORM"] = "offscreen"      # 无头渲染，避免抢占桌面
    env["DSH_SHOT_DELAY"] = "4200"            # 留足时间给布局与图标
    failed = 0

    for name, theme, (w, h) in SHOTS:
        target = OUT / name
        print(f"[shot] {name} ({theme} {w}x{h}) …", flush=True)
        proc = _run([sys.executable, str(ROOT / "main.py"), "--demo", "--no-scan",
                     f"--theme={theme}", f"--size={w}x{h}", f"--shot={target}"], env)
        if target.exists() and target.stat().st_size > 10_000:
            print(f"        -> {target.relative_to(ROOT)}  "
                  f"{target.stat().st_size / 1024:.0f} KB")
        else:
            failed += 1
            print("        -> FAILED")
            for line in (proc.stdout or proc.stderr or "").strip().splitlines()[-6:]:
                print("           " + line)

    name, theme = DIALOG_SHOT
    target = OUT / name
    print(f"[shot] {name} ({theme} 对话框) …", flush=True)
    proc = _run([sys.executable, str(Path(__file__).resolve()), "--dialog",
                 f"--out={target}", f"--theme={theme}"], env)
    if target.exists() and target.stat().st_size > 5_000:
        print(f"        -> {target.relative_to(ROOT)}  {target.stat().st_size / 1024:.0f} KB")
    else:
        failed += 1
        print("        -> FAILED")
        for line in (proc.stdout or proc.stderr or "").strip().splitlines()[-6:]:
            print("           " + line)
    return failed


def render_dialog(out: Path, theme: str) -> int:
    """渲染“全局书签搜索”对话框（本文件以 --dialog 参数在子进程中调用）。"""
    sys.path[:0] = [str(ROOT), str(ROOT / "libs")]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    app = QApplication([])
    import main as M
    from ui import dialogs as DLG
    from ui import theme as TH

    M.ensure_cjk_font(app)
    TH.set_theme(theme)
    app.setStyleSheet(M.stylesheet())

    # 结果行来自同一套演示树，保证与主界面截图完全一致
    rows: list[dict] = []

    def walk(node, source: str, path: list[str]) -> None:
        for child in node.children:
            if child.is_folder:
                walk(child, source, path + [child.name])
            else:
                rows.append({
                    "source": source,
                    "name": child.name,
                    "url": child.url,
                    "folder": " / ".join(path) or "书签栏",
                    "date": time.strftime("%Y-%m-%d", time.localtime(child.date_added)),
                })

    for source, tree in (("Google Chrome", M.demo_tree()),
                         ("Microsoft Edge", M._demo_small_tree(12)),
                         ("Mozilla Firefox", M._demo_small_tree(9, 4))):
        walk(tree, source, [])

    def search(keyword: str, folder: str, _days: int) -> list[dict]:
        hits = []
        for row in rows:
            if keyword and keyword.lower() not in (row["name"] + row["url"]).lower():
                continue
            if folder and folder not in row["folder"]:
                continue
            hits.append(row)
        # 按加入时间倒序，让多个来源交错出现（截图上能看出是“跨浏览器”搜索）
        hits.sort(key=lambda r: r["date"], reverse=True)
        return hits

    dlg = DLG.GlobalSearchDialog(search)
    dlg.resize(1120, 620)
    dlg.search()
    for column, width in ((0, 150), (1, 210), (2, 330), (3, 210)):
        dlg.results.setColumnWidth(column, width)
    dlg.show()
    app.processEvents()
    ok = dlg.grab().save(str(out), "PNG")
    print("dialog:", out, "ok" if ok else "FAILED", flush=True)
    return 0 if ok else 1


def check() -> int:
    problems = []
    for name, _theme, _size in SHOTS:
        path = OUT / name
        if not path.exists():
            problems.append(f"{name}: 缺失")
        elif path.stat().st_size < 10_000:
            problems.append(f"{name}: 体积异常 {path.stat().st_size} 字节")
        else:
            print(f"PASS {name}  {path.stat().st_size / 1024:.0f} KB")
    path = OUT / DIALOG_SHOT[0]
    if not path.exists():
        problems.append(f"{DIALOG_SHOT[0]}: 缺失")
    else:
        print(f"PASS {DIALOG_SHOT[0]}  {path.stat().st_size / 1024:.0f} KB")
    for item in problems:
        print(f"FAIL {item}")
    return 0 if not problems else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--dialog" in args:
        target = OUT / DIALOG_SHOT[0]
        shot_theme = DIALOG_SHOT[1]
        for arg in args:
            if arg.startswith("--out="):
                target = Path(arg.split("=", 1)[1])
            elif arg.startswith("--theme="):
                shot_theme = arg.split("=", 1)[1]
        sys.exit(render_dialog(target, shot_theme))
    if "--check" in args:
        sys.exit(check())
    sys.exit(0 if generate() == 0 else 1)
