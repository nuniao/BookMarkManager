# -*- coding: utf-8 -*-
"""阶段二自检：加密书签的解密 / 写回往返验证（合成各类加密样本）。

用法: python tools/check_secure.py
"""
from __future__ import annotations

import gzip
import json
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "libs"))

from core import browsers, secure  # noqa: E402

WORK = ROOT / "_selftest" / "secure"

SAMPLE = {
    "checksum": "",
    "roots": {
        "bookmark_bar": {
            "children": [
                {"date_added": "13300000000000000", "guid": "g1", "id": "10",
                 "name": "搜狗书签一", "type": "url", "url": "https://www.sogou.com/"},
                {"children": [
                    {"date_added": "13300000000000001", "guid": "g2", "id": "11",
                     "name": "QQ 书签", "type": "url", "url": "https://browser.qq.com/"},
                    {"date_added": "13300000000000002", "guid": "g3", "id": "12",
                     "name": "360 书签", "type": "url", "url": "https://browser.360.cn/"},
                ], "date_added": "13300000000000000", "guid": "g4", "id": "13",
                 "name": "国产内核", "type": "folder"},
            ],
            "date_added": "13300000000000000", "date_modified": "13300000000000000",
            "guid": "g0", "id": "1", "name": "书签栏", "type": "folder",
        },
        "other": {"children": [], "date_added": "0", "date_modified": "0",
                  "id": "2", "name": "其他书签", "type": "folder"},
        "synced": {"children": [], "date_added": "0", "date_modified": "0",
                   "id": "3", "name": "移动设备书签", "type": "folder"},
    },
    "version": 1,
}

PLAIN = json.dumps(SAMPLE, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def encode_variants() -> dict[str, bytes]:
    """构造各种"加密"样本（模拟国产内核的常见形态）。

    注意每个样本的密钥都刻意避开其它 Codec 的候选表，
    这样才能如实检验"每种形态是否由对应 Codec 解出"。
    """
    return {
        "plain": PLAIN,
        "gzip": gzip.compress(PLAIN, mtime=0),
        "zlib": zlib.compress(PLAIN, 9),
        "xor": secure.xor_bytes(PLAIN, b"\x5a"),
        "xor_key": secure.xor_bytes(PLAIN, b"keyzz"),
        "vigenere": secure.xor_bytes(PLAIN, b"rollkey8"),
        "offset": b"SEBK" + b"\x00\x00\x00\x01" + PLAIN,
    }


# 期望每个样本由哪个 Codec 解出（xor_key 是通用异或解法，可覆盖多种异或形态）
EXPECT_CODEC = {
    "plain": {"plain"},
    "gzip": {"gzip"},
    "zlib": {"zlib"},
    "xor": {"xor", "xor_key"},
    "xor_key": {"xor_key"},
    "vigenere": {"xor_key", "vigenere"},
    "offset": {"offset"},
}


def roundtrip(name: str, blob: bytes) -> bool:
    """解密 → 校验 → 写回 → 再解密，全链路验证。"""
    decoded = secure.decode_bookmarks(blob, name)
    tree = browsers.html_io.from_chrome_json(decoded.data, source=name)
    sites = tree.count_sites()
    ok_decode = (sites == 3)
    expect = EXPECT_CODEC.get(name, set())
    codec_ok = (not expect) or decoded.codec in expect
    print(f"  [{name:9s}] 解密方式={decoded.codec:9s} {decoded.detail} "
          f"→ {sites} 条书签 {'✓' if ok_decode else '✗'} "
          f"codec{'符合预期' if codec_ok else '与预期不符(' + str(expect) + ')'}")

    path = WORK / f"{name}_Bookmarks"
    path.write_bytes(blob)
    loaded = secure.load_bookmark_file(path, name)
    assert json.loads(json.dumps(loaded))["roots"], "读取失败"
    loaded["roots"]["bookmark_bar"]["children"][0]["name"] = "改名后的书签"
    secure.save_bookmark_file(path, loaded, name)
    again = secure.load_bookmark_file(path, name)
    new_name = again["roots"]["bookmark_bar"]["children"][0]["name"]
    ok_write = (new_name == "改名后的书签")
    print(f"             写回后重新读取：首条名称={new_name!r} "
          f"{'✓' if ok_write else '✗'}")
    return ok_decode and ok_write and codec_ok


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    print("=" * 74)
    print("加密书签：解密 / 写回 往返验证")
    print("=" * 74)
    all_ok = True
    for name, blob in encode_variants().items():
        try:
            all_ok &= roundtrip(name, blob)
        except Exception as exc:  # noqa: BLE001
            print(f"  [{name:9s}] ✗ 失败：{type(exc).__name__}: {exc}")
            all_ok = False

    print("\n" + "=" * 74)
    print("加密识别（looks_encrypted）与诊断报告")
    print("=" * 74)
    for name in ("plain", "gzip", "xor", "xor_key", "offset"):
        path = WORK / f"{name}_Bookmarks"
        flag = secure.looks_encrypted(path)
        print(f"  {name:9s} 判定为加密 = {flag}")

    report = secure.diagnose(WORK / "xor_key_Bookmarks")
    print("\n诊断报告示例（对 xor_key 样本）：")
    for line in report.splitlines():
        print("   ", line)

    # 真实的明文浏览器文件应判为"未加密"
    hits = browsers.scan(stats=False)
    real = [p for h in hits for p in h.profiles]
    if real:
        print(f"\n真实浏览器文件：{real[0].bookmark_file}")
        print(f"   looks_encrypted = {secure.looks_encrypted(real[0].bookmark_file)}"
              f"（明文应为 False）")
        print(f"   能正常读取 = {browsers.read_profile(real[0]).count_sites()} 条")

    # 无法识别的内容必须给出明确错误，而不是崩掉
    unknown = WORK / "unknown_Bookmarks"
    unknown.write_bytes(bytes(range(256)) * 8)
    try:
        secure.load_bookmark_file(unknown, "qq")
        print("\n✗ 未知格式居然读取成功了（不应该）")
        all_ok = False
    except NotImplementedError as exc:
        print(f"\n未知格式按预期报错：{str(exc)[:70]}…")

    print("\n" + ("✅ 阶段二：解密 / 写回 / 诊断 全部通过" if all_ok
                  else "❌ 存在失败项，见上文"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
