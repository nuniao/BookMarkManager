"""版本一致性自检：发布前确认 5 处对得上。

用法：
    python tools/check_version.py          # 校验，全部一致时退出码 0
    python tools/check_version.py --tag    # 额外打印应打的 git tag 名
    python tools/check_version.py --notes  # 打印当前版本的更新日志段落

检查项：
  1. main.py 的 APP_VERSION
  2. assets/version_info.txt 的 filevers / prodvers
  3. assets/version_info.txt 的 FileVersion / ProductVersion / Comments
  4. tools/make_release.py 里两个 zip 文件名
  5. 更新日志.md 有当前版本的段落且日期与 Build 一致（仅本地留存，缺失只提醒）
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


def section_body(text: str, heading: str) -> str:
    """取出更新日志中某个 `## ` 标题下的正文（到下一个 `## ` 为止）。"""
    start = text.find(heading)
    if start < 0:
        return ""
    rest = text[start + len(heading):]
    end = rest.find("\n## ")
    body = rest if end < 0 else rest[:end]
    return body.strip().strip("-").strip()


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

    # ---- 5. 更新日志（本地文档，不入库）----
    # 该文件按需求只留在本机、不随仓库发布，所以缺失时只提醒、不判失败，
    # 否则别人 clone 下来跑这个脚本会永远 FAIL。
    changelog_path = ROOT / "更新日志.md"
    changelog = ""
    if changelog_path.exists():
        changelog = changelog_path.read_text(encoding="utf-8")
    want_date = f"{build[:4]}-{build[4:6]}-{build[6:]}"
    heading = f"## [{major}.{minor}.{patch}] - {want_date}"
    if not changelog:
        print(f"  [提醒] 未找到 {changelog_path.name}（该文件不入库）；"
              f"本次发布应补上 {tag} 的段落")
    else:
        check("更新日志 有当前版本段落", heading in changelog, f"期望标题 “{heading}”")
        body = section_body(changelog, heading)
        check("更新日志 该版本段落有内容", bool(re.search(r"^[-*] ", body, re.M)),
              "段落里至少要有一条 - 条目")
        # [未发布] 段应当在下个版本发布时清空并并入版本段落
        pending = section_body(changelog, "## [未发布]")
        if pending:
            print(f"  [提示] 更新日志的 [未发布] 段还有内容（{len(pending.splitlines())} 行），"
                  f"若本次要发布，记得并入 {tag} 段落并清空")

    print()
    if fails:
        print(f"结果：PASS {checked - len(fails)} / FAIL {len(fails)}")
        return 1
    print(f"结果：PASS {checked} / FAIL 0")
    if "--tag" in sys.argv[1:]:
        print(f"应打标签：{tag}")
    if "--notes" in sys.argv[1:]:
        body = section_body(changelog, heading)
        print("\n=== 更新日志：当前版本段落 ===\n")
        print(body or "（没有找到该版本段落）")
        print("\n=== 结束 ===\n")
    print(f"提示：发布前执行 git tag -a {tag} -m \"书签管理器 {app_version}\" 并推送")
    return 0


if __name__ == "__main__":
    sys.exit(main())
