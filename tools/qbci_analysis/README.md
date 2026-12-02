# 搜狗浏览器 QBCI01 加密分析脚本（未破解）

> ⚠️ **状态：未破解（Failed）** —— 这些脚本是排查过程的留存证据，**不可当作可用成果使用**。

## 背景

`书签管理器` 项目在扫描搜狗浏览器书签时，发现 `Bookmarks_01` 文件是私有加密格式
（魔数 `QBCI01`），无法读取。本目录脚本用于**逆向分析其加密机制**。

## 结论（详见 `docs/搜狗加密机制分析报告.md`）

| 结论 | 证据 |
|------|------|
| AES-256 实现正确 | FIPS-197 向量回环通过 |
| 搜狗账号/Cookie 层 = 标准 Chromium 体系 | `Local State → os_crypt.encrypted_key`（DPAPI 前缀） |
| `v10` 密文用主密钥解 **失败** | GCM TAG 校验全部不通过 |
| `QBCI01` 与 `os_crypt` **密钥不通用** | 全参数穷举 30+ 组合均为随机噪声 |
| `QBCI01` 是**流密码 + 独立密钥体系** | 熵 7.9999 / 长度非 16 对齐 / 零重复块 |
| 本机账号库**无有效样本** | 全盘扫描仅 7 行空密码记录 |

**最终建议**：不做 `QBCI01` 逆向，改用官方「导出收藏夹 → HTML」通道。

## 脚本清单

| 脚本 | 用途 |
|------|------|
| `_qb.py` | QBCI01 头部结构初探 |
| `_qb_analyze.py` | QBCI01 结构分析（早期，含已证伪的假设） |
| `_qb_probe2.py` | QBCI01 头尾结构解析 |
| `_qb_stat.py` | 熵 / 重复块 / 分组特征判定（**关键证据**） |
| `_qb_sweep.py` | QBCI01 全参数穷举（**关键否定证据**） |
| `_qb_crack.py` | 纯 Python AES + DPAPI + CTR 变体穷举（失败） |
| `_qb_sogou.py` | AES-256 迭代流 + 6 种密钥候选（失败） |
| `_sg_probe.py` | AES FIPS 回环 + 各库加密列探测 |
| `_sg_login.py` | 账号库密码解密尝试 |
| `_sg_find.py` | 全盘扫描含账号/Cookie 的库 |
| `_sg_v10_test.py` | GCM TAG 校验决定性测试（**关键否定证据**） |

## 运行方式

脚本原位于项目根目录，内部含 `sys.path.insert(0, ".")` 等相对路径引用。
从本目录运行前，请回到项目根目录，或自行调整路径：

```bash
cd E:/个人工作台/书签管理器
C:/Users/Cedar/.workbuddy/binaries/python/versions/3.13.12/python.exe tools/qbci_analysis/_qb_stat.py
```

> 注意：部分脚本读取的是**本机真实搜狗数据目录**的绝对路径
> （`C:\Users\Cedar\AppData\Local\Sogou\...`），换机器需相应修改。
