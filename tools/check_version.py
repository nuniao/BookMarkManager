"""版本一致性自检：发布前确认 4 处版本字符串完全对得上。

用法：
    python tools/check_version.py          # 校验，全部一致时退出码 0
    python tools/check_version.py --tag    # 额外打印应打的 git tag 名

检查项：
  1. main.py 的 APP_VERSION
  2. assets/version_info.txt 的 filevers / prodvers
  3. assets/version_info.txt 的 FileVersion / ProductVersion / Comments
  4. tools/make_release.py 里两个 zip 文件名
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

fails: list[str] = []
checked = 0


def check(label: str, ok: bool, detail: str = "") -> None:
    global checked
    checked += 1
    if ok:
        print(f"  [PASS] {label}" + (f" — {detail}" if detail else ""))
    else:
        print(f"  [FAIL] {label}" + (f" — {detail}" if detail else ""))
        fails.append(label)


def main() -> int:
    # ---- 1. 单一事实源：main.py APP_VERSION ----
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', main_src, re.M)
    if not match:
        print("无法在 main.py 中找到 APP_VERSION")
        return 2
    app_version = match.group(1)
    ver_match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+) Build (\d{8})", app_version)
    if not ver_match:
        print(f"APP_VERSION 格式不符：{app_version!r}（应形如 1.1.1 Build 20261202）")
        return 2
    major, minor, patch, build = ver_match.groups()
    tag = f"v{major}.{minor}.{patch}"
    print(f"APP_VERSION = {app_version}（tag 建议：{tag}）")

    # ---- 2/3. 版本信息资源 ----
    vinfo = (ROOT / "assets" / "version_info.txt").read_text(encoding="utf-8")
    nums = f"({major}, {minor}, {patch}, 0)"
    check("version_info filevers", f"filevers={nums}" in vinfo,
          f"期望 filevers={nums}")
    check("version_info prodvers", f"prodvers={nums}" in vinfo,
          f"期望 prodvers={nums}")
    check("version_info FileVersion", f"'FileVersion', '{major}.{minor}.{patch}.0'" in vinfo)
    check("version_info ProductVersion", f"'ProductVersion', '{app_version}'" in vinfo)
    check("version_info Comments", f"'Comments', 'Build {build}'" in vinfo)

    # ---- 4. 发布包文件名 ----
    release_src = (ROOT / "tools" / "make_release.py").read_text(encoding="utf-8")
    names = re.findall(r'"(书签管理器_v[^"]+\.zip)"', release_src)
    check("make_release 声明了两个 zip 名", len(names) == 2, f"实际 {len(names)} 个")
    for kind in ("目录版", "单文件版"):
        want = f"书签管理器_{tag}_Build{build}_{kind}.zip"
        check(f"make_release {kind}文件名", want in names, f"期望 {want}")

    print()
    if fails:
        print(f"结果：PASS {checked - len(fails)} / FAIL {len(fails)}")
        return 1
    print(f"结果：PASS {checked} / FAIL 0")
    if "--tag" in sys.argv[1:]:
        print(f"应打标签：{tag}")
    print(f"提示：发布前执行 git tag -a {tag} -m \"书签管理器 {app_version}\" 并推送")
    return 0


if __name__ == "__main__":
    sys.exit(main())
