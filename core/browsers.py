# -*- coding: utf-8 -*-
"""浏览器书签适配 + 自动扫描。

支持三种存储形态：
  * chromium-json : Chromium 系 Bookmark 文件（JSON），覆盖 Chrome/Edge/Brave/Opera/
                    Vivaldi/Chromium，以及 QQ 浏览器、搜狗、360、2345、猎豹等国产内核；
  * firefox-sqlite: Firefox 的 places.sqlite；
  * encrypted     : 书签文件被加密（gzip/异或/自定义），读取前需先解密，见 secure.py。

扫描策略：注册表 + 已知安装目录 + 全部盘符（含非系统盘）遍历，
再结合 Local State / profiles.ini 枚举所有用户配置（Profile）。
"""
from __future__ import annotations

import base64
import configparser
import json
import os
import shutil
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import html_io
from .model import Bookmark, chrome_time

# --------------------------------------------------------------------------
# 浏览器目录
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class BrowserSpec:
    """一款浏览器的识别信息。"""

    key: str
    name: str
    color: str
    fmt: str                       # chromium-json / firefox-sqlite
    dirs: tuple[str, ...]          # 可能存放用户数据的目录（支持 {盘符} 展开）
    encrypted: bool = False        # 该内核是否可能加密书签
    note: str = ""
    exe: tuple[str, ...] = ()      # 主程序 exe 名（取真实图标 / 打开网页用），可多个候选


def _local(*parts: str) -> str:
    base = os.environ.get("LOCALAPPDATA", "")
    return os.path.join(base, *parts) if base else ""


def _roaming(*parts: str) -> str:
    base = os.environ.get("APPDATA", "")
    return os.path.join(base, *parts) if base else ""


# 路径里的 {d} 会替换为每个盘符根目录；{local}/{roaming}/{home} 为环境变量
SPECS: tuple[BrowserSpec, ...] = (
    BrowserSpec("chrome", "Google Chrome", "#4285F4", "chromium-json",
                (_local("Google", "Chrome", "User Data"),
                 r"{d}\Google\Chrome\User Data",
                 r"{d}\Program Files\Google\Chrome\User Data"),
                exe=("chrome.exe",)),
    BrowserSpec("edge", "Microsoft Edge", "#0F9D58", "chromium-json",
                (_local("Microsoft", "Edge", "User Data"),
                 r"{d}\Microsoft\Edge\User Data",
                 r"{d}\Program Files\Microsoft\Edge\User Data"),
                exe=("msedge.exe",)),
    BrowserSpec("brave", "Brave", "#FB542B", "chromium-json",
                (_local("BraveSoftware", "Brave-Browser", "User Data"),
                 r"{d}\BraveSoftware\Brave-Browser\User Data"),
                exe=("brave.exe",)),
    BrowserSpec("vivaldi", "Vivaldi", "#EF3939", "chromium-json",
                (_local("Vivaldi", "User Data"), r"{d}\Vivaldi\User Data"),
                exe=("vivaldi.exe",)),
    BrowserSpec("opera", "Opera", "#FF1B2D", "chromium-json",
                (_roaming("Opera Software", "Opera Stable"),
                 _local("Programs", "Opera"),
                 r"{d}\Opera\Opera Stable"),
                exe=("opera.exe", "launcher.exe")),
    BrowserSpec("chromium", "Chromium", "#8AB4F8", "chromium-json",
                (_local("Chromium", "User Data"), r"{d}\Chromium\User Data"),
                exe=("chrome.exe",)),
    BrowserSpec("firefox", "Mozilla Firefox", "#FF7139", "firefox-sqlite",
                (_roaming("Mozilla", "Firefox"),
                 _local("Mozilla", "Firefox"),
                 r"{d}\Mozilla Firefox\Profiles",
                 r"{d}\Firefox\Profiles"),
                exe=("firefox.exe",)),
    BrowserSpec("qq", "QQ 浏览器", "#1D8CF8", "chromium-json",
                (_local("Tencent", "QQBrowser", "User Data"),
                 _local("QQBrowser", "User Data"),
                 _roaming("Tencent", "QQBrowser", "User Data"),
                 r"{d}\Program Files\Tencent\QQBrowser\User Data",
                 r"{d}\Tencent\QQBrowser\User Data",
                 r"{d}\QQBrowser\User Data"), encrypted=True,
                note="国产内核，书签可能加密", exe=("QQBrowser.exe",)),
    BrowserSpec("sogou", "搜狗高速浏览器", "#FF6A00", "chromium-json",
                (_local("Sogou", "SogouExplorer", "User Data"),
                 _local("SogouExplorer", "User Data"),
                 _roaming("Sogou", "SogouExplorer", "User Data"),
                 _roaming("SogouExplorer", "User Data"),
                 r"{d}\SogouExplorer\SogouExplorer\User Data",
                 r"{d}\Program Files\Sogou\SogouExplorer\User Data",
                 r"{d}\Sogou\SogouExplorer\User Data",
                 r"{d}\SogouExplorer\User Data"), encrypted=True,
                note="书签文件名为 Bookmarks_01，多为 QBCI 加密",
                exe=("SogouExplorer.exe", "SogouExplorerWebKit.exe")),
    BrowserSpec("360se", "360 安全浏览器", "#22C55E", "chromium-json",
                (_local("360Chrome", "Chrome", "User Data"),
                 _roaming("360se6", "User Data"),
                 _local("360se6", "User Data"),
                 r"{d}\360Chrome\Chrome\User Data",
                 r"{d}\Program Files\360\360Chrome\Chrome\User Data",
                 r"{d}\360se6\User Data"), encrypted=True,
                note="书签常为 360sefav 加密格式", exe=("360se.exe",)),
    BrowserSpec("360ee", "360 极速浏览器", "#16A34A", "chromium-json",
                (_local("360ChromeCE", "Chrome", "User Data"),
                 r"{d}\360ChromeCE\Chrome\User Data",
                 r"{d}\360Chrome\ChromeCE\User Data"), encrypted=True,
                note="国产内核，书签常加密", exe=("360chrome.exe",)),
    BrowserSpec("2345", "2345 加速浏览器", "#2563EB", "chromium-json",
                (r"{d}\2345Explorer\User Data",
                 r"{d}\Program Files\2345Explorer\User Data"), encrypted=True,
                exe=("2345Explorer.exe",)),
    BrowserSpec("liebao", "猎豹浏览器", "#F59E0B", "chromium-json",
                (r"{d}\liebao\User Data",
                 r"{d}\Program Files\LieBao\User Data"), encrypted=True,
                exe=("liebao.exe",)),
    BrowserSpec("maxthon", "傲游浏览器", "#0EA5E9", "chromium-json",
                (_roaming("Maxthon5", "Users"), r"{d}\Maxthon\User Data"),
                exe=("Maxthon.exe", "mxup.exe")),
    BrowserSpec("uc", "UC 浏览器", "#F97316", "chromium-json",
                (r"{d}\UCBrowser\User Data",), exe=("UCBrowser.exe",)),
    BrowserSpec("doubao", "豆包浏览器", "#3B82F6", "chromium-json",
                (_local("Doubao", "User Data"), r"{d}\Doubao\User Data"),
                exe=("Doubao.exe",)),
    BrowserSpec("quark", "夸克浏览器 / 夸克网盘", "#7C3AED", "chromium-json",
                (_local("QuarkCloudDrive", "User Data"),
                 _local("Quark", "User Data"),
                 r"{d}\Quark\User Data"),
                exe=("quark_cloud_drive.exe", "Quark.exe")),
)

SPEC_BY_KEY = {s.key: s for s in SPECS}

# 书签文件候选：用通配匹配，避免那些不叫 Bookmarks 的内核被漏掉
#   Chrome/Edge/Brave… : Bookmarks、Bookmarks.bak
#   搜狗               : Bookmarks_01（QBCI 加密）
#   360 安全浏览器      : 360sefav / 360sefav.dat
#   Firefox            : places.sqlite
BOOKMARK_PATTERNS = ("Bookmarks", "Bookmarks.bak", "Bookmarks_*",
                     "360sefav", "360sefav.dat", "places.sqlite")
# 通配候选里要排除的目录名（它们是备份目录，不是书签文件）
SKIP_NAMES = {"bak", "backup", "bookmarks.bak.bak"}
# 加密/私有格式的头部特征：命中即认为"识别但不支持解密"
PRIVATE_MAGIC = {
    b"QBCI01": "搜狗 QBCI 加密格式",
    b"360sefav": "360 安全浏览器 sefav 格式",
}


def magic_hint(path: Path) -> str:
    """识别文件头属于哪种私有格式，用于给出可读提示。"""
    try:
        head = path.open("rb").read(16)
    except OSError:
        return ""
    for magic, label in PRIVATE_MAGIC.items():
        if head.startswith(magic):
            return label
    return ""


def spec_of(key: str) -> BrowserSpec | None:
    return SPEC_BY_KEY.get(key)


def resolve_paths(spec: BrowserSpec) -> list[Path]:
    """把 spec 的模板路径展开成真实候选目录（含所有盘符）。"""
    out: list[Path] = []
    letters = _drive_letters()
    seen: set[str] = set()
    for raw in spec.dirs:
        if not raw:
            continue
        for letter in letters if "{d}" in raw else [None]:
            text = raw.replace("{d}", letter) if letter else raw
            text = (text.replace("{local}", os.environ.get("LOCALAPPDATA", ""))
                        .replace("{roaming}", os.environ.get("APPDATA", ""))
                        .replace("{home}", os.path.expanduser("~")))
            if not text:
                continue
            path = Path(text)
            key = str(path).lower()
            if key not in seen:
                seen.add(key)
                out.append(path)
    return out


def _drive_letters() -> list[str]:
    """返回形如 ['C:', 'D:'] 的可用盘符。"""
    letters = []
    for code in range(ord("C"), ord("Z") + 1):
        root = f"{chr(code)}:\\"
        if os.path.exists(root):
            letters.append(f"{chr(code)}:")
    return letters


_REGISTRY_ROOTS_CACHE: list[Path] | None = None


def _registry_roots() -> list[Path]:
    """从注册表补充浏览器安装路径（Uninstall 项里的 InstallLocation）。

    结果缓存：图标解析会对每个浏览器调用一次，17 款浏览器重复遍历三处注册表
    表项没有必要；同一次运行内安装位置不会变化。
    """
    global _REGISTRY_ROOTS_CACHE
    if _REGISTRY_ROOTS_CACHE is not None:
        return _REGISTRY_ROOTS_CACHE
    roots: list[Path] = []
    try:
        import winreg  # type: ignore
    except ImportError:
        _REGISTRY_ROOTS_CACHE = roots
        return roots
    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    keywords = ("chrome", "edge", "firefox", "brave", "vivaldi", "opera", "chromium",
                "qqbrowser", "sogou", "360", "2345", "liebao", "maxthon", "uc",
                "doubao", "quark")
    for hive, sub in keys:
        try:
            with winreg.OpenKey(hive, sub) as root_key:
                for i in range(winreg.QueryInfoKey(root_key)[0]):
                    try:
                        name = winreg.EnumKey(root_key, i)
                        with winreg.OpenKey(root_key, name) as item:
                            def val(field: str) -> str:
                                try:
                                    return str(winreg.QueryValueEx(item, field)[0])
                                except OSError:
                                    return ""
                            display = (val("DisplayName") or name).lower()
                            if not any(k in display for k in keywords):
                                continue
                            loc = val("InstallLocation")
                            if loc:
                                roots.append(Path(loc))
                    except OSError:
                        continue
        except OSError:
            continue
    _REGISTRY_ROOTS_CACHE = roots
    return roots


# --------------------------------------------------------------------------
# 扫描结果
# --------------------------------------------------------------------------
@dataclass
class ProfileInfo:
    """一个浏览器用户配置（Profile）。"""

    spec: BrowserSpec
    profile_dir: Path
    profile_name: str
    bookmark_file: Path
    encrypted: bool = False
    readable: bool = True
    error: str = ""
    sites: int = 0
    folders: int = 0


@dataclass
class BrowserHit:
    """扫描到的一处浏览器安装。"""

    spec: BrowserSpec
    user_data: Path
    version: str = ""
    profiles: list[ProfileInfo] = field(default_factory=list)

    @property
    def sites(self) -> int:
        return sum(p.sites for p in self.profiles)

    @property
    def folders(self) -> int:
        return sum(p.folders for p in self.profiles)


def _read_version(user_data: Path) -> str:
    """尽量从可执行文件或 Local State 取版本号。"""
    state = user_data / "Local State"
    if state.exists():
        try:
            data = json.loads(state.read_text(encoding="utf-8", errors="ignore"))
            ver = (data.get("user_experience_metrics") or {}).get("stability", {})
            for key in ("stats_version", "last_launch_time"):
                if ver.get(key):
                    return str(ver[key])
        except (OSError, ValueError):
            pass
    for exe in ("Application/chrome.exe", "Application/msedge.exe", "Application/brave.exe",
                "chrome.exe", "msedge.exe", "firefox.exe"):
        path = user_data.parent / exe if not exe.startswith("Application") else user_data / exe
        if path.exists():
            return "已安装"
    return ""


def _looks_encrypted(path: Path, spec: BrowserSpec) -> bool:
    """判断书签文件是否疑似被加密（统一交给 secure 模块判定）。"""
    from . import secure
    return secure.looks_encrypted(path)


def _find_bookmark_file(profile_dir: Path) -> Path | None:
    """在一个 Profile 目录里找书签文件（支持非标准命名，如搜狗 Bookmarks_01）。

    明文 JSON 优先，其次私有加密格式；忽略 bak / backup 之类的备份目录。
    """
    found: list[tuple[int, Path]] = []
    for pattern in BOOKMARK_PATTERNS:
        for path in sorted(profile_dir.glob(pattern)):
            if not path.is_file():
                continue
            if path.name.lower() in SKIP_NAMES:
                continue
            priority = 2 if not _looks_encrypted(path, None) else 1
            if path.name == "places.sqlite":
                priority = 3
            found.append((priority, path))
    if not found:
        return None
    found.sort(key=lambda item: (-item[0], item[1].name))
    return found[0][1]


def _profiles_of_chromium(user_data: Path, spec: BrowserSpec) -> list[ProfileInfo]:
    """枚举 Chromium 系的所有 Profile（Default / Profile 1 / 自定义目录）。"""
    infos: list[ProfileInfo] = []
    candidates: list[Path] = []
    state = user_data / "Local State"
    if state.exists():
        try:
            data = json.loads(state.read_text(encoding="utf-8", errors="ignore"))
            info = data.get("profile", {}).get("info_cache", {})
            for name in info:
                candidates.append(user_data / name)
        except (OSError, ValueError):
            pass
    if (user_data / "Default").exists():
        candidates.append(user_data / "Default")
    try:
        for child in user_data.iterdir():
            if child.is_dir() and (child.name.startswith("Profile ") or child.name == "Default"):
                candidates.append(child)
    except OSError:
        pass

    seen: set[str] = set()
    for profile_dir in candidates:
        if not profile_dir.is_dir():
            continue
        key = str(profile_dir).lower()
        if key in seen:
            continue
        seen.add(key)
        path = _find_bookmark_file(profile_dir)
        if path is not None:
            infos.append(ProfileInfo(spec=spec, profile_dir=profile_dir,
                                     profile_name=profile_dir.name,
                                     bookmark_file=path,
                                     encrypted=_looks_encrypted(path, spec)))
    return infos


def _profiles_of_firefox(root: Path, spec: BrowserSpec) -> list[ProfileInfo]:
    """通过 profiles.ini 或目录扫描找 Firefox 的 places.sqlite。"""
    infos: list[ProfileInfo] = []
    candidates: list[Path] = []
    ini = root / "profiles.ini"
    if ini.exists():
        parser = configparser.ConfigParser()
        try:
            parser.read(ini, encoding="utf-8")
            for section in parser.sections():
                if not section.lower().startswith("profile"):
                    continue
                rel = parser.get(section, "IsRelative", fallback="1") == "1"
                path = parser.get(section, "Path", fallback="")
                if not path:
                    continue
                base = root / path if rel else Path(path)
                candidates.append(base)
        except (configparser.Error, OSError):
            pass
    for pattern in ("*/places.sqlite", "*/*/places.sqlite", "places.sqlite"):
        try:
            candidates.extend(p.parent for p in root.glob(pattern))
        except OSError:
            pass

    seen: set[str] = set()
    for profile_dir in candidates:
        if not profile_dir.is_dir():
            continue
        key = str(profile_dir).lower()
        if key in seen:
            continue
        seen.add(key)
        path = profile_dir / "places.sqlite"
        if path.exists():
            infos.append(ProfileInfo(spec=spec, profile_dir=profile_dir,
                                     profile_name=profile_dir.name,
                                     bookmark_file=path))
    return infos


def probe_path(path: Path, browser_key: str) -> BrowserHit | None:
    """手动添加用：在给定文件 / 目录里找到书签并统计。"""
    spec = SPEC_BY_KEY.get(browser_key)
    if spec is None:
        # 通用 Chromium：按文件名推断
        fmt = "firefox-sqlite" if path.name.lower() == "places.sqlite" else "chromium-json"
        spec = BrowserSpec(browser_key or "custom", f"手动添加（{path.parent.name}）",
                           "#8B5CF6", fmt, (), encrypted=False, note="手动指定")
    profiles: list[ProfileInfo] = []

    if path.is_file():
        name = path.name.lower()
        if name == "places.sqlite":
            profiles.append(ProfileInfo(spec=spec, profile_dir=path.parent,
                                        profile_name=path.parent.name, bookmark_file=path))
        elif name in ("bookmarks", "bookmarks.bak") or path.suffix.lower() == ".json":
            profiles.append(ProfileInfo(spec=spec, profile_dir=path.parent,
                                        profile_name=path.parent.name, bookmark_file=path,
                                        encrypted=_looks_encrypted(path, spec)))
        elif path.suffix.lower() in (".html", ".htm"):
            return None
    elif path.is_dir():
        profiles = (_profiles_of_chromium(path, spec) if spec.fmt == "chromium-json"
                    else _profiles_of_firefox(path, spec))
        if not profiles:
            # 再向下找一层（常见于选了 User Data 或安装目录）
            for child in list(path.iterdir())[:40]:
                if child.is_dir():
                    found = (_profiles_of_chromium(child, spec)
                             if spec.fmt == "chromium-json"
                             else _profiles_of_firefox(child, spec))
                    profiles.extend(found)
    if not profiles:
        return None

    hit = BrowserHit(spec=spec, user_data=path if path.is_dir() else path.parent,
                     version="手动添加", profiles=profiles)
    _fill_stats([hit], include_encrypted=True)
    return hit


def _registry_user_data(spec: BrowserSpec) -> list[Path]:
    """从注册表里找该浏览器的数据目录（国产内核常把路径写在注册表）。

    例如搜狗：HKCU\\Software\\Sogou\\SogouExplorer 默认值 = 安装根目录，
    用户数据则在 %LOCALAPPDATA%\\Sogou\\SogouExplorer\\User Data。
    这里把注册表里出现的、看起来像安装/数据根目录的值都收集起来，
    交给调用方在这些根目录附近找 User Data。
    """
    roots: list[Path] = []
    try:
        import winreg  # type: ignore
    except ImportError:
        return roots

    # 每个浏览器 key 对应的注册表位置与安装目录名
    probes: dict[str, tuple[tuple[int, str], ...]] = {
        "sogou": ((winreg.HKEY_CURRENT_USER, r"Software\Sogou\SogouExplorer"),),
        "qq": ((winreg.HKEY_CURRENT_USER, r"Software\Tencent\QQBrowser"),),
        "360se": ((winreg.HKEY_CURRENT_USER, r"Software\360Chrome"),),
    }
    for hive, sub in probes.get(spec.key, ()):
        try:
            with winreg.OpenKey(hive, sub) as key:
                values: list[str] = []
                try:
                    values.append(str(winreg.QueryValueEx(key, "")[0]))
                except OSError:
                    pass
                for i in range(winreg.QueryInfoKey(key)[1]):
                    try:
                        name, value, _type = winreg.EnumValue(key, i)
                        if isinstance(value, str) and value[:2] in ("C:", "D:", "E:", "F:"):
                            values.append(value)
                            del name
                    except OSError:
                        continue
                for raw in values:
                    candidate = Path(raw)
                    if candidate.is_dir():
                        roots.append(candidate)
        except OSError:
            continue
    return roots


def _nearby_user_data(roots: list[Path]) -> list[Path]:
    """在注册表给出的根目录附近找 User Data 目录（含一层子目录）。"""
    out: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        for candidate in (root / "User Data", root / "SogouExplorer" / "User Data",
                          root / "QQBrowser" / "User Data", root):
            key = str(candidate).lower()
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_dir() and any(candidate.glob("Local State")):
                out.append(candidate)
        try:
            for child in root.iterdir():
                if not child.is_dir():
                    continue
                cand = child / "User Data"
                key = str(cand).lower()
                if key not in seen and cand.is_dir():
                    seen.add(key)
                    out.append(cand)
        except OSError:
            continue
    return out


def scan(stats: bool = True, include_encrypted: bool = True,
         extra_paths: list[str] | None = None) -> list[BrowserHit]:
    """扫描本机所有已知浏览器，返回扫描结果（不读入完整书签，仅统计）。

    三条线索并用：内置路径模板（含全部盘符）、注册表里的安装/数据目录、
    调用方手动指定的路径。同一目录只算一次，避免重复列出。
    """
    hits: list[BrowserHit] = []
    seen_paths: set[str] = set()

    def collect(user_data: Path, spec: BrowserSpec) -> None:
        key = str(user_data).lower()
        if key in seen_paths:
            return
        try:
            if not user_data.is_dir():
                return
        except OSError:
            return
        profiles = (_profiles_of_chromium(user_data, spec)
                    if spec.fmt == "chromium-json"
                    else _profiles_of_firefox(user_data, spec))
        if not profiles:
            return
        seen_paths.add(key)
        hits.append(BrowserHit(spec=spec, user_data=user_data,
                               version=_read_version(user_data), profiles=profiles))

    # 1) 内置路径模板
    for spec in SPECS:
        for user_data in resolve_paths(spec):
            collect(user_data, spec)

    # 2) 注册表给出的数据目录（国产内核常写在这里）
    for spec in SPECS:
        if spec.fmt != "chromium-json":
            continue
        for user_data in _nearby_user_data(_registry_user_data(spec)):
            collect(user_data, spec)

    # 3) 注册表 Uninstall 项里的安装位置附近再找一遍
    for root in _registry_roots():
        for spec in SPECS:
            for cand in (root / "User Data", root / "Chrome" / "User Data",
                         root / "Browser" / "User Data",
                         root / "SogouExplorer" / "User Data"):
                collect(cand, spec)

    # 手动指定的额外路径
    for raw in extra_paths or []:
        path = Path(raw)
        if path.is_dir():
            for spec in SPECS:
                collect(path, spec)

    if stats:
        _fill_stats(hits, include_encrypted)
    return hits


def _fill_stats(hits: list[BrowserHit], include_encrypted: bool) -> None:
    """并发统计各 Profile 的书签数（加密文件只标记，不解析）。"""
    jobs: list[ProfileInfo] = [p for h in hits for p in h.profiles]
    if not jobs:
        return

    def work(prof: ProfileInfo) -> None:
        if prof.encrypted and not include_encrypted:
            prof.readable = False
            prof.error = "书签已加密"
            return
        try:
            root = read_profile(prof)
            prof.sites = root.count_sites()
            prof.folders = root.count_folders()
            prof.readable = True
        except Exception as exc:  # noqa: BLE001 - 单点失败不影响整体扫描
            prof.readable = False
            hint = magic_hint(prof.bookmark_file)
            detail = f"{type(exc).__name__}: {exc}"
            if hint:
                detail = (f"{hint}，暂不支持解密读取"
                          f"（可先用该浏览器自带的“导出收藏夹”功能导出为 HTML，"
                          f"再用本软件的“导入 HTML”加入）")
            prof.error = detail

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(work, jobs))


# --------------------------------------------------------------------------
# 读取
# --------------------------------------------------------------------------
def read_profile(prof: ProfileInfo) -> Bookmark:
    """读取一个 Profile 的书签树。"""
    if prof.spec.fmt == "firefox-sqlite":
        return read_firefox(prof.bookmark_file)
    return read_chromium(prof.bookmark_file, source=prof.spec.key)


def read_chromium(path: Path, source: str = "") -> Bookmark:
    """读取 Chromium 系 Bookmarks 文件（必要时先解密）。"""
    if _looks_encrypted(path, spec_of(source) or SPECS[0]):
        from . import secure
        data = secure.load_bookmark_file(path, source)
    else:
        # utf-8-sig 同时兼容带 BOM 的 Bookmarks 文件；errors="ignore" 会静默
        # 吞掉非法字节并破坏 JSON 结构，这里改为严格解码，坏文件应明确报错。
        data = json.loads(path.read_text(encoding="utf-8-sig", errors="strict"))
    if not isinstance(data, dict) or "roots" not in data:
        raise ValueError("不是有效的 Chromium 书签文件")
    return html_io.from_chrome_json(data, source=source)


def _connect_readonly(path: Path) -> sqlite3.Connection:
    """只读连接 places.sqlite，尽量包含 WAL 中的最新数据。

    旧实现固定带 ``immutable=1``：SQLite 会完全忽略 ``-wal``，如果 Firefox
    正在运行、最近的书签还没合并进主库，读到的就是旧快照。优先用普通只读
    连接（能看到 WAL）；若因文件锁或缺少 -shm 打不开，再退回 immutable。
    """
    base = f"file:{path.as_posix()}?mode=ro"
    conn = None
    try:
        conn = sqlite3.connect(base, uri=True, timeout=3)
        conn.execute("SELECT 1 FROM moz_bookmarks LIMIT 1").fetchone()
        return conn
    except sqlite3.Error:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        return sqlite3.connect(base + "&immutable=1", uri=True)


def read_firefox(path: Path) -> Bookmark:
    """读取 Firefox places.sqlite 中的书签（moz_bookmarks / moz_places）。"""
    conn = _connect_readonly(path)
    try:
        rows = conn.execute(
            "SELECT b.id, b.parent, b.title, b.type, p.url, b.dateAdded, b.lastModified, "
            "b.position FROM moz_bookmarks b "
            "LEFT JOIN moz_places p ON b.fk = p.id "
            "ORDER BY b.parent, b.position"
        ).fetchall()
    finally:
        conn.close()

    # Firefox 内置顶层根（分区）id -> 分区键，用于写回时归位
    ROOT_PARTITION = {2: "menu", 3: "toolbar", 4: "unfiled", 5: "mobile"}
    TAGS_ROOT = 6          # id=6 是标签根（tags），不是书签内容

    nodes: dict[int, Bookmark] = {}
    children: dict[int, list[int]] = {}
    for bid, parent, title, btype, url, added, modified, _pos in rows:
        node = Bookmark(
            name=title or (url or ""),
            url=url or "" if btype == 1 else "",
            date_added=int((added or 0) / 1_000_000) or int(time.time()),
            date_modified=int((modified or 0) / 1_000_000) or 0,
            source="firefox", id=str(bid),
        )
        if btype == 3:      # 查询类"智能书签"目录：跳过
            continue
        nodes[bid] = node
        children.setdefault(parent, []).append(bid)

    def build(bid: int) -> Bookmark:
        node = nodes[bid]
        node.children = [build(c) for c in children.get(bid, []) if c in nodes]
        return node

    root = Bookmark(name="Firefox 书签", source="firefox")
    # 根节点 id=1 的子节点即 4 个内置分区根（2/3/4/5）与标签根（6）。
    # 空文件夹同样保留（旧实现会静默丢弃空的顶层文件夹）；标签根不是书签内容，
    # 跳过它，避免把标签当成普通文件夹展示或重复写回。
    for bid in children.get(1, []):
        if bid not in nodes or bid == TAGS_ROOT:
            continue
        child = build(bid)
        # 顶层分区节点（2/3/4/5）本身也要标记分区，供写回归位
        if bid in ROOT_PARTITION:
            child.partition = ROOT_PARTITION[bid]
        root.children.append(child)
    if not root.children:      # 兜底：合并所有顶层
        for bid in list(children.get(0, [])) + list(children.get(1, [])):
            if bid in nodes and bid != TAGS_ROOT:
                root.children.append(build(bid))
    return root


# --------------------------------------------------------------------------
# 写入
# --------------------------------------------------------------------------
def backup_file(path: Path, backup_dir: Path) -> Path | None:
    """备份一个文件到 backup_dir，返回备份文件路径。

    SQLite（Firefox places.sqlite）在 WAL 模式下，最近的事务可能还在
    ``places.sqlite-wal`` 里；只备份主库会得到一个缺少最新改动的旧快照。
    因此把 ``-wal`` / ``-shm`` 一并复制成 ``<备份名>-wal`` / ``-shm``。
    """
    if not path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target = backup_dir / f"{path.parent.name}_{path.name}_{stamp}.bak"
    index = 1
    while target.exists():
        target = backup_dir / f"{path.parent.name}_{path.name}_{stamp}_{index}.bak"
        index += 1
    shutil.copy2(path, target)
    for suffix in ("-wal", "-shm"):
        side = Path(str(path) + suffix)
        if side.exists():
            try:
                shutil.copy2(side, Path(str(target) + suffix))
            except OSError:
                pass          # 附属文件复制失败不影响主库备份
    return target


def write_chromium(path: Path, root: Bookmark, source: str = "") -> None:
    """写入 Chromium 系 Bookmarks 文件（原子替换 + 加密内核走 secure 写回）。"""
    data = html_io.chrome_style_json(root)
    spec = spec_of(source)
    if spec is not None and spec.encrypted:
        from . import secure
        if secure.looks_encrypted(path):
            secure.save_bookmark_file(path, data, source)
            return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=3), encoding="utf-8")
    os.replace(tmp, path)


# Firefox 内置顶层根 id <-> 分区键
_FF_ROOT_BY_PARTITION = {"menu": 2, "toolbar": 3, "unfiled": 4, "mobile": 5}
_FF_PARTITION_BY_ROOT = {v: k for k, v in _FF_ROOT_BY_PARTITION.items()}


def write_firefox(path: Path, root: Bookmark) -> None:
    """把书签树写回 Firefox places.sqlite（保留内置根与分区归属）。

    与旧实现的关键差异：
      * 不再把全部顶层节点硬塞进 parent=2（书签菜单）；
      * 按节点的 partition（menu/toolbar/unfiled/mobile）归位到内置根
        2/3/4/5；未标记分区的节点落到"其他书签"（4），而非菜单；
      * 分区名节点（"书签菜单/书签工具栏/其他书签/移动设备书签"）不再
        重建为普通文件夹——它们就是内置根本身，重建会产生重复层级；
      * 保留 id=6 的标签根（tags）及其标签记录，也绝不删除 moz_places 中的
        浏览历史（只回收本次新插入且未被引用的 place 行）。
    """
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        cur = conn.cursor()
        # 只清理 4 个内置根（菜单 2 / 工具栏 3 / 其他 4 / 移动设备 5）下的书签内容。
        # 必须连同其子孙一起删除：只删顶层行会把子文件夹/书签留成 parent 指向
        # 已删除行的孤儿记录。旧实现用 "DELETE FROM moz_bookmarks WHERE id > 5"，
        # 又会连带删除 id=6 的标签根（tags）及其下所有标签 —— 那是用户数据。
        cur.execute("""
            WITH RECURSIVE doomed(id) AS (
                SELECT id FROM moz_bookmarks WHERE parent IN (2, 3, 4, 5)
                UNION
                SELECT b.id FROM moz_bookmarks b JOIN doomed d ON b.parent = d.id
            )
            DELETE FROM moz_bookmarks WHERE id IN (SELECT id FROM doomed)
        """)
        now = int(time.time() * 1_000_000)
        created_places: set[int] = set()

        def place_id(url: str) -> int:
            cur.execute("SELECT id FROM moz_places WHERE url = ?", (url,))
            row = cur.fetchone()
            if row:
                return int(row[0])
            cur.execute(
                "INSERT INTO moz_places (url, title, rev_host, visit_count, hidden, typed, "
                "frecency, guid) VALUES (?,?,?,0,0,0,0,?)",
                (url, url, _firefox_rev_host(url), _new_guid()))
            new_id = int(cur.lastrowid)
            created_places.add(new_id)
            return new_id

        def insert(node: Bookmark, parent: int, position: int) -> None:
            if node.is_folder:
                cur.execute(
                    "INSERT INTO moz_bookmarks (type, parent, position, title, dateAdded, "
                    "lastModified, guid) VALUES (2, ?, ?, ?, ?, ?, ?)",
                    (parent, position, node.name, now, now, _new_guid()))
                folder_id = int(cur.lastrowid)
                for i, child in enumerate(node.children):
                    insert(child, folder_id, i)
            else:
                pid = place_id(node.url)
                cur.execute(
                    "INSERT INTO moz_bookmarks (type, parent, position, title, fk, dateAdded, "
                    "lastModified, guid) VALUES (1, ?, ?, ?, ?, ?, ?, ?)",
                    (parent, position, node.name, pid, now, now, _new_guid()))

        # 按分区聚合顶层节点：识别"分区名文件夹"并把它本身当作内置根
        buckets: dict[str, list[Bookmark]] = {k: [] for k in _FF_ROOT_BY_PARTITION}
        for child in root.children:
            part, is_root_wrapper = _classify_top(child)
            if is_root_wrapper:
                # 该节点就是内置根本身（如"书签工具栏"）：拆掉包装层，
                # 把它的子节点直接挂到内置根下，避免多出一层重复文件夹。
                buckets[part].extend(child.children)
            else:
                buckets[part].append(child)

        # 依次写入每个内置根；位置从 0 连续编号
        for part, nodes in buckets.items():
            if not nodes:
                continue
            pid = _FF_ROOT_BY_PARTITION[part]
            for i, node in enumerate(nodes):
                insert(node, pid, i)

        # 只回收“本次写入中新插入、最终却没有被任何书签引用”的 moz_places。
        # 绝不能像旧实现那样 DELETE 所有未被书签引用的 place —— moz_places 同时
        # 是浏览历史主表，那条语句会把用户全部历史记录清空。
        for pid in created_places:
            cur.execute(
                "DELETE FROM moz_places WHERE id = ? AND id NOT IN "
                "(SELECT fk FROM moz_bookmarks WHERE fk IS NOT NULL)", (pid,))
        conn.commit()
    finally:
        conn.close()


# Firefox 内置根的名称 -> 分区键（用于把"分区名文件夹"识别成根）
_FF_PARTITION_BY_NAME = {
    "书签菜单": "menu", "菜单": "menu",
    "书签工具栏": "toolbar", "工具栏": "toolbar",
    "其他书签": "unfiled", "未分类书签": "unfiled",
    "移动设备书签": "mobile", "移动书签": "mobile",
}


def _classify_top(node: Bookmark) -> tuple[str, bool]:
    """判断一个顶层节点属于哪个内置根分区，以及它是否"分区根本身"。

    返回 (分区键, 是否为分区根包装节点)。
      * 节点带 partition 字段（由 read_firefox 标记）→ 它就是内置根本身 → (分区, True)
      * 节点名称恰是内置根名（用户手动建的"书签工具栏"等）→ 视为根本身 → (分区, True)
      * 其余节点 → 归入 unfiled（"其他书签"），作为普通内容保留 → (unfiled, False)

    仅当节点是"分区根本身"时才需要拆包装（把子项提升到内置根下）；
    普通同名内容的文件夹应保留，不拆。
    """
    if node.partition in _FF_ROOT_BY_PARTITION:
        return node.partition, True
    name = (node.name or "").strip()
    if name in _FF_PARTITION_BY_NAME:
        return _FF_PARTITION_BY_NAME[name], True
    return "unfiled", False


def _firefox_rev_host(url: str) -> str:
    """Firefox moz_places.rev_host：反转主机名并补尾点，不是反转整条 URL。"""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    if not host:
        return ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    return host.rstrip(".")[::-1] + "."


def _new_guid() -> str:
    """生成 Firefox 要求的 12 字符 base64url GUID（9 字节随机量无填充）。"""
    return base64.urlsafe_b64encode(os.urandom(9)).decode("ascii")


# --------------------------------------------------------------------------
# 打开书签
# --------------------------------------------------------------------------
# 允许直接交给浏览器的 URL 前缀：明确带 scheme，绝不会被当成命令行开关
SAFE_URL_PREFIXES = ("http://", "https://", "ftp://", "file://")


def open_url(url: str, browser_key: str = "") -> bool:
    """用指定浏览器或默认浏览器打开网址。

    只接受白名单 scheme，并拒绝以 ``-`` 开头的字符串：旧实现把书签 URL 原样
    传给 ``Popen([exe, url])``，一条形如 ``--disable-web-security`` 的“书签”
    会被浏览器当成启动参数执行。
    """
    import subprocess
    import webbrowser

    target = (url or "").strip()
    if not target or target.startswith("-"):
        return False
    if not target.lower().startswith(SAFE_URL_PREFIXES):
        return False
    try:
        if browser_key:
            exe = _find_exe(browser_key)
            if exe:
                subprocess.Popen([exe, target])  # noqa: S603
                return True
        return webbrowser.open(target)
    except OSError:
        return False


# 卸载项 DisplayName 里可能出现的别名（小写子串），用于把注册表项对回 spec。
_UNINSTALL_ALIASES: dict[str, tuple[str, ...]] = {
    "chrome": ("google chrome", "chrome"),
    "edge": ("microsoft edge", "edge"),
    "brave": ("brave",),
    "vivaldi": ("vivaldi",),
    "opera": ("opera",),
    "chromium": ("chromium",),
    "firefox": ("firefox", "mozilla"),
    "qq": ("qq浏览器", "qqbrowser", "tencent"),
    "sogou": ("搜狗", "sogou"),
    "360se": ("360安全浏览器", "360se", "360"),
    "360ee": ("360极速浏览器", "360chrome", "360极速", "360"),
    "2345": ("2345",),
    "liebao": ("猎豹", "liebao"),
    "maxthon": ("傲游", "maxthon"),
    "uc": ("uc浏览器", "ucbrowser", "uc"),
    "doubao": ("豆包", "doubao"),
    "quark": ("夸克", "quark"),
}

# 卸载项 (DisplayName 小写, DisplayIcon) 缓存：注册表只读一次
_UNINSTALL_ENTRIES: list[tuple[str, str]] | None = None


def _load_uninstall_entries() -> list[tuple[str, str]]:
    """扫描三个 Uninstall 键，建立 (DisplayName 小写, DisplayIcon) 列表并缓存。"""
    global _UNINSTALL_ENTRIES
    if _UNINSTALL_ENTRIES is not None:
        return _UNINSTALL_ENTRIES
    entries: list[tuple[str, str]] = []
    try:
        import winreg  # type: ignore
    except ImportError:
        _UNINSTALL_ENTRIES = entries
        return entries
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    for hive, sub in roots:
        try:
            with winreg.OpenKey(hive, sub) as root_key:
                for i in range(winreg.QueryInfoKey(root_key)[0]):
                    try:
                        name = winreg.EnumKey(root_key, i)
                        with winreg.OpenKey(root_key, name) as item:
                            def val(field: str) -> str:
                                try:
                                    return str(winreg.QueryValueEx(item, field)[0])
                                except OSError:
                                    return ""
                            display = (val("DisplayName") or name).lower()
                            icon = val("DisplayIcon")
                            if display and icon:
                                entries.append((display, icon))
                    except OSError:
                        continue
        except OSError:
            continue
    _UNINSTALL_ENTRIES = entries
    return entries


def _icon_to_exe(icon: str, spec: BrowserSpec) -> str:
    """从卸载项的 DisplayIcon 值反推出主程序 exe 路径（存在才返回）。

    * 形如 ``路径\\exe.exe,0`` → 直接取 exe 本体；
    * 形如 ``路径\\icon.ico``（豆包即如此）→ 在同目录找 spec.exe 命名的 exe；
    * 都不是 exe → 在同目录找 spec.exe 命名的 exe（兜底）。
    """
    raw = icon.split(",")[0].strip().strip('"').strip()
    if not raw:
        return ""
    p = Path(raw)
    if p.suffix.lower() == ".exe":
        return str(p) if p.exists() else ""
    # icon.ico / 资源 dll 等：在同目录里找该浏览器真实 exe 名
    if p.parent and p.parent.is_dir():
        for name in spec.exe:
            cand = p.parent / name
            if cand.exists():
                return str(cand)
    return ""


def _registry_uninstall_exe(spec: BrowserSpec) -> str:
    """通过卸载项的 DisplayIcon 定位浏览器主程序。

    这是最稳的一条线索：多数安装包会在 Uninstall 键登记 DisplayIcon，
    常直接指向 exe 本身或其同目录图标文件，据此可定位装在非系统盘、
    exe 名与内核名不一致的浏览器（如夸克网盘 ``quark_cloud_drive.exe``、
    豆包 ``Doubao.exe``），而不必猜测安装目录。
    """
    aliases = _UNINSTALL_ALIASES.get(spec.key, (spec.key.lower(), spec.name.lower()))
    for display, icon in _load_uninstall_entries():
        if any(a in display for a in aliases):
            exe = _icon_to_exe(icon, spec)
            if exe:
                return exe
    return ""


def _find_exe(browser_key: str) -> str:
    """在注册表和常见路径中查找浏览器主程序。

    线索优先级：卸载项 DisplayIcon（最稳，覆盖非系统盘/异名 exe）
    → 卸载项安装目录附近 → 用户数据目录及其安装根（含 Application 子目录）。
    主程序名统一来自 BrowserSpec.exe，单一来源、避免重复维护。
    """
    spec = spec_of(browser_key)
    names = list(spec.exe) if spec and spec.exe else [f"{browser_key}.exe"]

    # 1) 卸载项 DisplayIcon 直接给出主程序（豆包 / 夸克主要靠这条）
    if spec is not None:
        exe = _registry_uninstall_exe(spec)
        if exe:
            return exe

    # 2) 卸载项记录的安装目录附近找 exe
    for root in _registry_roots():
        for name in names:
            cand = root / name
            if cand.exists():
                return str(cand)
            for sub in root.glob(f"*/{name}"):
                return str(sub)

    # 3) 用户数据目录（User Data）及其安装根、Application 子目录附近找 exe
    if spec is not None:
        for base in resolve_paths(spec):
            for parent in (base, base / "Application", base.parent, base.parent / "Application"):
                for name in names:
                    cand = parent / name
                    if cand.exists():
                        return str(cand)
    return ""
