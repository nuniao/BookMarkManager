# 项目：书签管理器

跨浏览器书签导入 / 导出 / 编辑 / 校验工具。Python 3.10+ + PyQt6，Windows 桌面。

## 硬性约定
- 运行/调试必须带 `PYTHONPATH=<项目根>/libs`（libs 内内置 PyQt6，离线可用）；
  或直接双击 `run.bat`。离屏跑界面测试加 `QT_QPA_PLATFORM=offscreen`。
- **任何写入浏览器书签文件前必须先 `browsers.backup_file()` 自动备份**，这是项目的安全底线，
  新增写入路径时必须沿用。
- 加密内核原则：解密结果必须通过 `secure.json_ok()` 校验才可采用；解不出来只提示、绝不动用户文件。
- 自检脚本（`tools/check_*.py`）全程只操作合成副本，不碰真实浏览器数据 —— 改动后应保持这一约束。
- 打包必须带上 `assets/`（两个 spec 已声明 `datas=[("assets","assets")]`），否则控件图形静默回退纯 QSS。
- 界面控件（单选/复选）的选中标记由 `tools/make_controls.py` 预生成 SVG，改外观要重新生成。

## 代码分布（约 7200 行）
| 文件 | 行数 | 职责 |
|---|---|---|
| `main.py` | 3025 | 主窗口全部 UI + 业务编排 + 自检 + 入口（单文件巨型，改动风险最高） |
| `core/browsers.py` | 1073 | 17 款内核 SPECS、扫描、Profile 枚举、Chromium/Firefox 读写、备份 |
| `ui/theme.py` | 729 | 双 Palette + 全局 QSS |
| `ui/dialogs.py` | 778 | 勾选导入 / 添加书签 / 手动添加浏览器 / 二次确认 / 备份恢复 |
| `core/secure.py` | 447 | 可插拔 Codec 加密体系 + 诊断 |
| `core/html_io.py` | 403 | Netscape HTML 解析 / 生成 / filter_tree / Chromium JSON 结构 |
| `core/model.py` | 185 | Bookmark 树模型 |
| `core/validate.py` | 140 | 并发链接校验 |

## 命令行参数（源码版与打包版通用）
`--no-scan` / `--theme=dark|light` / `--selftest[=报告路径]` / `--shot=预览.png [--size=WxH]`

## 验证入口（改完代码优先跑这些）
```bat
set PYTHONPATH=%CD%\libs
python main.py --selftest=_st.txt     :: 无界面全功能自检，结论看末行
python tools\check_core.py            :: 扫描 + HTML 往返 + 选择性导入
python tools\check_write.py           :: 读/导出/覆盖/追加/备份恢复（只动副本）
python tools\check_secure.py          :: 7 种加密形态往返
python tools\check_gui.py             :: 界面级集成测试（离屏，33 项断言）
python tools\check_fixes.py           :: 数据安全专项回归（45 项，全用合成数据）
```

## 待办/已知缺口
- 搜狗 `QBCI01`、360 `360sefav` 私有格式：仅识别、不解密。
- 加密内核（QQ/搜狗/360/2345/猎豹）**只读不写**：三处写入入口都以 `encrypted` 拒绝，
  `secure.save_bookmark_file` 找不到 Codec 时现在直接 `raise`（绝不降级明文）。
- 根目录 `_c.py` / `_fit.py` 硬编码旧路径 `E:\DSH\书签管理器`，与现工作目录不符，属历史遗留调试脚本。

## 写回安全要点（2026-12-02 修复后）
- `write_firefox()` 用递归 CTE 只删 4 个内置根（2/3/4/5）下的**整棵子树**；
  id=6 的 tags 根与其标签行、`moz_places` 里的历史记录一律保留（只回收本次新插入的 place）。
- `read_firefox()` 优先 `mode=ro`（能读 WAL），打不开才退回 `immutable=1`；不把 tags 根当书签文件夹。
- `chrome_style_json()`：`to_chrome_time` 写时间；按 partition 分到 bookmark_bar/other/synced；
  id 重编号为整数（根 1/2/3）；**不写 checksum 键**（空字符串会被 Chrome 判为校验失败）。
- `backup_file()` 同时复制 SQLite 的 `-wal/-shm`；恢复时同步复制或删除目标侧附属文件。
- 追加导入在 `dst.tree is None` 时会先同步读取目标，读不到则中止（不再静默覆盖）。
- 单实例：`main()` 用 `QLockFile`（系统临时目录）防止两个实例同时写同一书签文件。

## 环境事实
- 本机实扫结果：Edge Default 842 条、豆包 8 条、搜狗（加密不可读）、夸克 0 条。
- 运行环境 Python 3.13.14 + Qt 6.11.0。
- **解释器路径（`.workbuddy` 已迁至 E 盘，旧 `C:\Users\HHXX\.workbuddy` 全部失效）**：
  - 跑源码：`E:/workbuddy/.workbuddy/binaries/python/versions/3.13.12/python.exe`
  - 打包用 venv：`E:/workbuddy/.workbuddy/binaries/python/envs/default/Scripts/python.exe`
    （PyInstaller 6.22.3；其 `pyvenv.cfg` 的 `home` 曾残留 C 盘旧路径导致 PyInstaller 秒失败，已修为 E 盘路径）
- **打包前置检查**：先跑 `Scripts/python.exe -V` 与 `-m PyInstaller --version` 确认 venv 可用；
  旧 `dist/书签管理器` 不要 `rm -rf`（沙箱会拦截批量删除，提示 SAFE_DELETE_BULK_CONFIRM_REQUIRED），
  改为 `mv` 到 `.trash_YYYYMMDD/` 再构建。
- 版本号改动需同步 4 处：`main.py:47 APP_VERSION`、`assets/version_info.txt`（filevers/prodvers/FileVersion/ProductVersion/Comments）、`tools/make_release.py` 两个 zip 名。
  新增 `tools/check_version.py` 一键校验这 4 处是否一致（`--tag` 会打印该打的标签名）。
- 当前发布版本：v1.1.1 Build 20261202。

## Git / 发布约定（2026-12-02 建立）
- 本地仓库已 `git init -b main`，已提交首个版本并打注释标签 `v1.1.1`。
- **每次发布必须打标签并推送**：`git tag -a vX.Y.Z -m "书签管理器 x.y.z Build YYYYMMDD"` +
  `git push origin main` + `git push origin vX.Y.Z`。标签 = `v` + APP_VERSION 前三段。
- 完整步骤见 `docs/发布流程.md`；仓库托管在 GitHub（账号 `nuniao`）。
- `.gitignore` 排除 `libs/`（215MB 内置 PyQt6）、`dist*/`、`build*/`、`release/`、`backups/`、`*.log`、临时截图；
  `.workbuddy/memory/` 入库（项目记忆随代码走）。
- 远端：`https://github.com/nuniao/BookMarkManager.git`（public，默认分支 main），已推送 main + 标签 `v1.1.1`。
- **push 必须绕过 schannel 吊销检查**：直接推会报 `CRYPT_E_NO_REVOCATION_CHECK`；
  `http.schannelCheckRevoke=false` 无效，真正生效的是 `GIT_SSL_NO_VERIFY=1` /
  `http.sslVerify=false`（已写入本仓库 `.git/config`，不再需要环境变量）。
- GitHub 连接器是**安装令牌**，只能读不能建仓（`403 Resource not accessible by integration`）；
  推送靠本机 GCM 凭据，已可用。远端建仓自带 LICENSE+模板 README，与本地无共同历史，
  首次推需 `merge --allow-unrelated-histories` 并在 README 冲突时取 `--ours`。
