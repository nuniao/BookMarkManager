# -*- coding: utf-8 -*-
"""加密书签支持（QQ / 搜狗 / 360 / 2345 / 猎豹等国产内核）。

设计原则
--------
1. **可插拔**：每种加解密方式是一个 Codec，注册在 CODECS 中，新增格式只加一个类。
2. **可验证**：解密结果必须能解析成合法的 Chromium 书签 JSON 才算成功，
   绝不"解出乱码还硬写回文件"。
3. **可回写**：解密时记住用了哪个 Codec（及其密钥），写回时按同样方式加密。
4. **安全到底**：全部探测失败时抛 NotImplementedError 并给出原因，
   界面只提示，不动用户文件。

覆盖形态：plain / gzip / zlib / offset(带头部前缀) / xor(单字节) /
          xor_key(固定多字节密钥) / vigenere(滚动密钥异或)

诊断：python tools/diagnose_secure.py "<书签文件路径>"
"""
from __future__ import annotations

import gzip
import json
import os
import zlib
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
# --------------------------------------------------------------------------
# 判定与工具
# --------------------------------------------------------------------------
def json_ok(raw: bytes) -> dict | None:
    """字节流是否为合法 Chromium 书签 JSON（含 BOM/UTF-16/GBK 兼容）。"""
    if not raw or len(raw) < 8:
        return None
    if raw[:15] == b"SQLite format 3":
        return None
    for enc in ("utf-8-sig", "utf-8", "utf-16", "gb18030"):
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if not text.lstrip().startswith("{"):
            continue
        try:
            data = json.loads(text)
        except ValueError:
            continue
        if isinstance(data, dict) and "roots" in data:
            return data
    return None


_XOR_TABLES: dict[int, bytes] = {}


def xor_bytes(raw: bytes, key: bytes) -> bytes:
    """按重复密钥异或。

    探测阶段会对同一个 10 MB 文件尝试 25 组候选密钥，旧实现用 Python 逐字节
    循环（每次 ~1000 万次迭代）会明显卡顿。这里单字节走 ``bytes.translate``，
    多字节用大整数一次异或，二者都在 C 层完成。
    """
    if not key:
        return raw
    if len(key) == 1:
        table = _XOR_TABLES.get(key[0])
        if table is None:
            k = key[0]
            table = bytes(b ^ k for b in range(256))
            _XOR_TABLES[key[0]] = table
        return raw.translate(table)
    n = len(key)
    stream = (key * (len(raw) // n + 1))[:len(raw)]
    return (int.from_bytes(raw, "big")
            ^ int.from_bytes(stream, "big")).to_bytes(len(raw), "big")


def printable(raw: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else "." for b in raw)


# 国产内核常见的固定密钥候选
CIPHER_KEYS: tuple[bytes, ...] = (
    b"sogou", b"Sogou", b"SOGOU", b"sogouexplorer", b"SogouExplorer",
    b"qqbrowser", b"QQBrowser", b"qq", b"tencent", b"Tencent",
    b"360se", b"360", b"360chrome", b"2345", b"liebao", b"LieBao",
    b"12345678", b"0123456789abcdef", b"bookmark", b"Bookmark",
    b"browser", b"chrome", b"Chromium", b"password", b"1234567890",
)


# --------------------------------------------------------------------------
# Codec
# --------------------------------------------------------------------------
class Codec:
    """一种加解密方式。name 为标识，label 为中文说明，key 记录探测出的密钥。"""

    name = "base"
    label = "未知"

    def __init__(self) -> None:
        self.key = b""

    def decode(self, raw: bytes) -> bytes | None:
        raise NotImplementedError

    def encode(self, raw: bytes) -> bytes:
        raise NotImplementedError

    def spawn(self) -> "Codec":
        """生成同类型的新实例（避免污染注册表里的模板）。"""
        return type(self)()


class PlainCodec(Codec):
    name = "plain"
    label = "明文 JSON"

    def decode(self, raw: bytes) -> bytes | None:
        return raw if json_ok(raw) else None

    def encode(self, raw: bytes) -> bytes:
        return raw


class GzipCodec(Codec):
    name = "gzip"
    label = "gzip 压缩"

    def decode(self, raw: bytes) -> bytes | None:
        if raw[:2] != b"\x1f\x8b":
            return None
        try:
            plain = gzip.decompress(raw)
        except OSError:
            return None
        return plain if json_ok(plain) else None

    def encode(self, raw: bytes) -> bytes:
        return gzip.compress(raw, mtime=0)


class ZlibCodec(Codec):
    name = "zlib"
    label = "zlib/deflate 压缩"

    def decode(self, raw: bytes) -> bytes | None:
        if raw[:1] != b"\x78":
            return None
        try:
            plain = zlib.decompress(raw)
        except zlib.error:
            return None
        return plain if json_ok(plain) else None

    def encode(self, raw: bytes) -> bytes:
        return zlib.compress(raw, 9)


class OffsetCodec(Codec):
    name = "offset"
    label = "头部带固定前缀"

    def decode(self, raw: bytes) -> bytes | None:
        for size in (4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 128, 256):
            if len(raw) <= size:
                break
            if json_ok(raw[size:]) is not None:
                self.key = raw[:size]
                return raw[size:]
        return None

    def encode(self, raw: bytes) -> bytes:
        return self.key + raw


class SingleXorCodec(Codec):
    name = "xor"
    label = "单字节异或"

    def decode(self, raw: bytes) -> bytes | None:
        if not raw:
            return None
        for first in (ord("{"), 0xEF, 0xFF, 0xFE):     # 含 UTF-16/BOM 开头的情形
            key = raw[0] ^ first
            for candidate in (key, (~key) & 0xFF):
                plain = xor_bytes(raw, bytes([candidate]))
                if json_ok(plain) is not None:
                    self.key = bytes([candidate])
                    return plain
        return None

    def encode(self, raw: bytes) -> bytes:
        return xor_bytes(raw, self.key or b"\x00")


class MultiXorCodec(Codec):
    """固定多字节密钥异或：候选密钥表 + 自动推导。"""

    name = "xor_key"
    label = "多字节密钥异或"

    def decode(self, raw: bytes) -> bytes | None:
        for key in CIPHER_KEYS:
            if len(key) < 2:        # 单字节异或交给 SingleXorCodec 精确处理
                continue
            plain = xor_bytes(raw, key)
            if json_ok(plain) is not None:
                self.key = key
                return plain
        derived = self._derive(raw)
        if derived and json_ok(xor_bytes(raw, derived)) is not None:
            self.key = derived
            return xor_bytes(raw, derived)
        return None

    @staticmethod
    def _derive(raw: bytes, max_len: int = 16) -> bytes:
        """已知明文推导重复异或密钥。

        Chromium 书签 JSON 是在 {"checksum":"","roots":… 之后接 roots 正文，
        这里对每个可能的密钥长度，用头部几段固定文字逐位求密钥并整体校验；
        若文本不在固定位置（例如带 Unicode 转义），再退回对一整行做锚定推导。
        """
        # 各段"已知明文"的假设起始位置（Chromium 标准结构）
        anchors = ((14, b"roots"), (23, b"bookmark_bar"))
        for length in range(1, max_len + 1):
            key = bytearray(length)
            unknown = [True] * length
            for offset, text in anchors:
                for i in range(length):
                    pos = offset + i
                    if pos < len(raw) and i < len(text) and unknown[i]:
                        key[i] = raw[pos] ^ text[i]
                        unknown[i] = False
            # 未确定的位置用首字节规律补（明文必为 '{'）
            for i in range(length):
                if unknown[i]:
                    key[i] = raw[i] ^ (ord("{") if i == 0 else 0)
            if json_ok(xor_bytes(raw, bytes(key))) is not None:
                return bytes(key)

        # 兜底：假定文件开头就是第一段已知明文（含 BOM / UTF-16 等情形）
        for length in range(1, max_len + 1):
            head = b'{"checksum":"","roots"'[:length]
            key = bytes(raw[i] ^ head[i] for i in range(min(length, len(raw))))
            if len(key) == length and json_ok(xor_bytes(raw, key)) is not None:
                return key
        return b""

    def encode(self, raw: bytes) -> bytes:
        return xor_bytes(raw, self.key or b"\x00")


class VigenereCodec(Codec):
    """滚动密钥异或（密钥是较长的可打印串）。"""

    name = "vigenere"
    label = "滚动密钥异或"

    def decode(self, raw: bytes) -> bytes | None:
        for key in CIPHER_KEYS:
            if len(key) < 4:
                continue
            plain = xor_bytes(raw, key)
            if json_ok(plain) is not None:
                self.key = key
                return plain
        return None

    def encode(self, raw: bytes) -> bytes:
        return xor_bytes(raw, self.key or b"\x00")


CODECS: tuple[Codec, ...] = (
    PlainCodec(), GzipCodec(), ZlibCodec(), OffsetCodec(),
    MultiXorCodec(), VigenereCodec(), SingleXorCodec(),
)
CODEC_BY_NAME = {c.name: c for c in CODECS}


# --------------------------------------------------------------------------
# 探测
# --------------------------------------------------------------------------
@dataclass
class Decoded:
    codec: str
    data: dict
    detail: str = ""
    trail: list[str] = field(default_factory=list)


def decode_bookmarks(raw: bytes, browser_key: str = "") -> Decoded:
    """依次尝试所有 Codec，返回第一个成功结果。"""
    trail: list[str] = []
    for proto in CODECS:
        codec = proto.spawn()
        try:
            plain = codec.decode(raw)
        except Exception as exc:  # noqa: BLE001
            trail.append(f"{codec.name}:异常{type(exc).__name__}")
            continue
        if plain is None:
            trail.append(f"{codec.name}:不匹配")
            continue
        data = json_ok(plain)
        if data is None:
            trail.append(f"{codec.name}:非书签JSON")
            continue
        _remember_codec(key_of(raw), codec)         # 记住实例（含密钥）
        return Decoded(codec=codec.name, data=data,
                       detail=f"{codec.label}（{len(raw)} → {len(plain)} 字节）",
                       trail=trail)
    raise NotImplementedError(
        f"{browser_key or '该浏览器'} 的书签文件已加密，未能识别其加密方式。"
        f"（尝试记录：{'、'.join(trail[:6])}）"
        f"可运行 tools/diagnose_secure.py 生成诊断报告"
    )


# 记住"某文件内容 → 使用的 codec 实例"，写回时复用同一密钥。
# 只保留最近 MAX_CODEC_MEMO 个，避免长期运行后无限增长。
MAX_CODEC_MEMO = 256
_CODEC_MEMO: OrderedDict[str, Codec] = OrderedDict()


def _remember_codec(key: str, codec: Codec) -> None:
    _CODEC_MEMO[key] = codec
    _CODEC_MEMO.move_to_end(key)
    while len(_CODEC_MEMO) > MAX_CODEC_MEMO:
        _CODEC_MEMO.popitem(last=False)


def key_of(raw: bytes) -> str:
    import hashlib
    return hashlib.sha256(raw[:4096]).hexdigest()


def looks_encrypted(path: Path) -> bool:
    """是否不是明文 JSON / gzip / SQLite（即疑似加密）。"""
    try:
        head = path.open("rb").read(16)
    except OSError:
        return False
    if not head:
        return False
    if head[:2] == b"\x1f\x8b" or head[:15] == b"SQLite format 3":
        return False
    for enc in ("utf-8-sig", "utf-8", "utf-16"):
        try:
            if head.decode(enc).lstrip()[:1] == "{":
                return False
        except (UnicodeDecodeError, LookupError):
            continue
    return True


# --------------------------------------------------------------------------
# 给 browsers.py 用的读写接口
# --------------------------------------------------------------------------
def load_bookmark_file(path: Path, browser_key: str) -> dict:
    """读取可能被加密的 Chromium 书签文件。"""
    if not path.exists():
        raise FileNotFoundError(path)
    raw = path.read_bytes()
    plain = json_ok(raw)
    if plain is not None:
        proto = PlainCodec()
        _remember_codec(key_of(raw), proto)
        return plain
    return decode_bookmarks(raw, browser_key).data


def save_bookmark_file(path: Path, data: dict, browser_key: str) -> None:
    """按原方式加密写回（先写临时文件再替换）。

    找不到可用的 Codec 时**拒绝写回**：旧实现会退化成 PlainCodec，等于把明文
    JSON 写进加密文件，浏览器随后会读不到任何书签（数据看似“全部丢失”）。
    """
    codec: Codec | None = None
    if path.exists():
        raw = path.read_bytes()
        codec = _CODEC_MEMO.get(key_of(raw))
        if codec is None:
            try:
                load_bookmark_file(path, browser_key)
                codec = _CODEC_MEMO.get(key_of(raw))
            except (NotImplementedError, OSError, ValueError):
                codec = None
    if codec is None:
        raise NotImplementedError(
            f"{browser_key or '该浏览器'} 的书签文件已加密，但未能识别其加密方式，"
            "已取消写回（不会把明文写入加密文件，原文件保持不变）。"
            "可先在该浏览器里“导出收藏夹”为 HTML，再用本软件导入/导出。")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    blob = codec.encode(payload)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(blob)
    os.replace(tmp, path)


# --------------------------------------------------------------------------
# 诊断
# --------------------------------------------------------------------------
def diagnose(path: Path) -> str:
    """对任意书签文件做解密诊断，返回可读报告。"""
    lines: list[str] = []
    if not path.exists():
        return f"文件不存在：{path}"
    raw = path.read_bytes()
    lines.append(f"文件：{path}")
    lines.append(f"大小：{len(raw)} 字节")
    lines.append(f"文件头：{raw[:32].hex(' ')}")
    lines.append(f"预览：{printable(raw[:64])}")
    if json_ok(raw) is not None:
        lines.append("▶ 结果：明文 JSON，无需解密")
        return "\n".join(lines)
    lines.append("▶ 开始尝试已知解密方式：")
    for proto in CODECS:
        codec = proto.spawn()
        try:
            plain = codec.decode(raw)
        except Exception as exc:  # noqa: BLE001
            lines.append(f"  [{codec.name:9s}] 异常 {type(exc).__name__}: {exc}")
            continue
        if plain is None:
            lines.append(f"  [{codec.name:9s}] 不匹配（{codec.label}）")
            continue
        data = json_ok(plain)
        if data is None:
            lines.append(f"  [{codec.name:9s}] 解出内容但不是书签 JSON")
            continue
        total = _count_urls(data.get("roots", {}))
        key_info = f"  密钥={codec.key!r}" if codec.key else ""
        lines.append(f"  [{codec.name:9s}] ✅ 成功：{codec.label}，共 {total} 条书签{key_info}")
        lines.append(f"             解出预览：{printable(plain[:100])}")
        lines.append(f"▶ 结果：可用「{codec.name}」方式读取与写回")
        return "\n".join(lines)
    lines.append("▶ 结果：所有已知方式均失败。请把本报告反馈给开发者以新增该内核的解密方式。")
    return "\n".join(lines)


def _count_urls(roots: dict) -> int:
    total = 0

    def walk(node) -> None:
        nonlocal total
        if not isinstance(node, dict):
            return
        if node.get("type") == "url":
            total += 1
        for child in node.get("children", []) or []:
            walk(child)

    for value in roots.values():
        if isinstance(value, dict):
            walk(value)
    return total
