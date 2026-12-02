# 书签管理器

跨浏览器书签导入 / 导出 / 编辑 / 校验工具（Python + PyQt6，Windows 桌面）。

当前版本 **v1.1.1 Build 20261202**

## 界面预览

主界面（浅色）：左侧是识别到的书签源，中间是书签树，右侧改单条书签，底部是分级日志。

<p align="center">
  <img src="docs/screenshots/main-light.png" width="880" alt="主界面 · 浅色主题">
</p>

暗色主题：

<p align="center">
  <img src="docs/screenshots/main-dark.png" width="880" alt="主界面 · 暗色主题">
</p>

最小窗口（1200×880）下自动收起顶部统计卡，左栏与书签树都不会被裁切：

<p align="center">
  <img src="docs/screenshots/main-compact.png" width="760" alt="主界面 · 最小窗口">
</p>

跨浏览器全局搜索（<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F</kbd>），一次查遍所有已载入的书签源：

<p align="center">
  <img src="docs/screenshots/global-search.png" width="880" alt="全局书签搜索">
</p>

> 以上截图均由 `python main.py --demo --shot=...` 生成：界面里的浏览器与书签**全部是合成示例**
> （公开站点首页），程序在该模式下不枚举注册表、不打开任何书签文件，因此可以放心公开。

## 快速开始

双击 `run.bat`，或：

```bat
set PYTHONPATH=%CD%\libs
python main.py
```

> `libs/` 内已内置 PyQt6（离线可用）。若要在别的机器部署：
> `pip install -r requirements.txt`。

命令行参数（源码版与打包版都支持）：

| 参数 | 说明 |
|---|---|
| `--no-scan` | 启动时不自动扫描 |
| `--theme=dark` / `--theme=light` | 指定初始主题 |
| `--selftest[=报告路径]` | 不开界面跑功能自检（打包版验证用） |
| `--shot=预览.png [--size=WxH]` | 自截图后退出（自检用） |
| `--demo` | 用**合成示例数据**启动，不读取任何真实书签（截图 / 演示用） |

## 打包成 exe

双击 **`build_exe.bat`**（或手动 `python -m PyInstaller --noconfirm --clean build_exe.spec`），
产物在 `dist\书签管理器\`，整个文件夹拷走即可用，目标机器**不需要装 Python**。

两种打包形态，按需选择：

| 形态 | 配置 | 产物 | 体积 | 启动 |
|---|---|---|---|---|
| **目录版（推荐）** | `build_exe.spec` | `dist\书签管理器\书签管理器.exe` + `_internal\` | 69 MB | 秒开 |
| **单文件版** | `build_onefile.spec` | `dist_onefile\书签管理器_单文件.exe` | 27.8 MB | 首次约 5–15 秒（每次启动都要解压运行时） |

```bat
:: 目录版
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build build_exe.spec
:: 单文件版
python -m PyInstaller --noconfirm --clean --distpath dist_onefile --workpath build_onefile build_onefile.spec
```

打包版验证方式（不带界面，结果写入报告文件并附退出码）：

```bat
dist\书签管理器\书签管理器.exe --selftest=%CD%\_selftest.txt
```

> **踩过的坑（已在配置里处理）**
> 1. **单文件版必须设 `runtime_tmpdir="."`**：PyInstaller 默认把运行时解压到系统
>    `%TEMP%`，本机临时目录不可写时会直接报 `Could not create temporary directory!`
>    而无法启动。改为解压到 exe 同目录后正常（因此单文件版**必须放在可写目录**，
>    不要放 Program Files）。
> 2. 用不到的 Qt 组件已排除（软件 OpenGL `opengl32sw.dll` 19.7MB、`Qt6Pdf.dll` 4.4MB 等），
>    目录版因此从 93MB 降到 69MB。
> 3. exe 已写入图标（`assets/app.ico`）与版本信息（`assets/version_info.txt`）。
> 4. 打包时若报 `PermissionError ... qwindows.dll`，是上一次运行的 exe 还没完全退出，
>    结束进程后重试即可。

打包后数据存放位置：

* 放在**可写目录**（如桌面、U 盘、D 盘）：备份与导出默认落在 exe 所在目录。
* 放在**只读目录**（如 `C:\Program Files`）：自动改用 `%LOCALAPPDATA%\书签管理器\`。

## 功能一览

| 需求 | 实现位置 | 说明 |
|---|---|---|
| 自动 / 手动识别浏览器 | `core/browsers.py` | 17 款内核；三条线索并用：内置路径模板（含 **C:–Z: 全部盘符**）、**注册表里的安装/数据目录**、手动指定路径 |
| 读写浏览器书签 | 同上 | Chromium 系 JSON、Firefox `places.sqlite`（SQLite 直读/直写） |
| 非标准书签文件名 | 同上 | 书签文件用**通配匹配**（`Bookmarks`、`Bookmarks.bak`、`Bookmarks_*`、`360sefav`、`places.sqlite`），因此搜狗的 `Bookmarks_01` 也能被发现 |
| 加密书签（QQ/搜狗/360/2345/猎豹） | `core/secure.py` | 可插拔 Codec：明文 / gzip / zlib / 头部前缀 / 单字节异或 / 多字节密钥异或 / 滚动密钥；**解密→编辑→按原方式加密回写** |
| 私有格式识别 | `core/browsers.py` + `core/secure.py` | 识别 `QBCI01`（搜狗）、`360sefav`（360）等私有头部，给出可读提示与替代方案，绝不写坏文件 |
| 加密诊断工具 | `tools/diagnose_secure.py` | 读不出来的内核，跑一下就能拿到诊断报告 |
| HTML 导入 / 导出 | `core/html_io.py` | Netscape 格式，兼容 Chrome/Edge/Firefox；导入时可勾选部分条目或整文件夹 |
| 跨浏览器导入 | `main.py` | 覆盖导入（默认）与追加导入（同名文件夹合并） |
| 导入前差异预览 | `main.py` | 二次确认页列出「新增 / 已存在 / 将被移除」条数与样例，先看清再写盘 |
| 失效书签归档 | `main.py` | 校验出的失效链接可一键归档到「失效归档」文件夹、导出 TSV 清单、单独重校验 |
| 备份快照对比 | `main.py` `ui/dialogs.py` | 任选两份 `backups/` 快照，按网址算出新增 / 删除 / 未变 |
| 跨浏览器全局搜索 | `main.py` `ui/dialogs.py` | `Ctrl+Shift+F` 搜遍所有已载入书签源的名称与网址，可按文件夹、时间范围过滤 |
| 加密书签导出引导 | `main.py` | 加密内核（QQ/搜狗/360）不可写时，引导用浏览器自带「导出收藏夹」走 HTML 导入 |
| 二次确认 + 自动备份 / 恢复 | `main.py` `ui/dialogs.py` | 危险操作需手打关键词；每次写入前自动备份，`backups/` 里可一键恢复 |
| 清空目标书签 | `main.py` | 二次确认 + 自动备份 |
| 书签编辑 | `main.py` | 增 / 改 / 删、移动到其他文件夹、右键菜单、双击打开 |
| 链接有效性校验 | `core/validate.py` | 并发 16 路，HEAD→GET 回退；区分有效 / 失效 / 存疑 / 跳过 |
| 窗口置顶 | `main.py` | 标题栏图钉按钮 |
| 操作日志 | `main.py` | 底部四色分级日志，带时间戳，可清空 / 导出 |
| 浅色 / 暗色主题 + 精致控件 | `ui/theme.py` + `assets/controls/` | 双调色板；单选 / 复选用 **SVG 图形资源**（圆点单选、勾选复选，含悬停/禁用态） |

### 界面控件说明

QSS 只能画边框与背景，画不出精致的选中标记，因此单选 / 复选的图形由
`tools/make_controls.py` 预生成为 SVG（浅色/暗色 × 单选/复选 × 6 种状态，共 24 个），
放在 `assets/controls/`，由 `ui/theme.py` 按当前主题注入样式表。

改动外观只要重新生成：

```bat
python tools\make_controls.py
python tools\make_icon.py
```

> 打包版必须带上 `assets/`（两个 spec 里已通过 `datas=[("assets", "assets")]` 声明），
> 否则控件图形与标题栏图标会缺失，冻结模式下会静默回退成纯 QSS 画法。

## 自检脚本（全部可复现）

```bat
set PYTHONPATH=%CD%\libs
python tools\check_core.py      :: 扫描 + HTML 往返 + 选择性导入
python tools\check_write.py     :: 读取/导出/覆盖/追加/备份恢复（只操作副本）
python tools\check_secure.py    :: 7 种加密形态的解密与写回往返
python tools\check_features.py  :: 5 项新功能专项（差异预览 / 失效归档 / 快照对比 / 全局搜索 / 导出引导）
python tools\check_fixes.py     :: 数据安全专项回归（69 项，全部使用合成数据）
python tools\check_gui.py       :: 界面级集成测试（离屏跑真实流程，33 项断言）
python tools\check_version.py   :: 核对版本号是否在 4 处一致（--tag 打印该打的标签）
python tools\diagnose_secure.py "<书签文件路径>"   :: 加密诊断
python tools\make_icon.py       :: 重新生成 assets\app.ico
python tools\make_controls.py   :: 重新生成单选/复选控件图形
python tools\make_shots.py      :: 生成 README 截图（--demo 合成数据，不碰真实书签）
python tools\make_release.py    :: 把打包产物压成分发 zip
```

## 已识别的浏览器（部分）

| 浏览器 | 用户数据目录（示例） | 书签文件 |
|---|---|---|
| Microsoft Edge | `%LOCALAPPDATA%\Microsoft\Edge\User Data` | `Bookmarks` |
| Google Chrome | `%LOCALAPPDATA%\Google\Chrome\User Data` | `Bookmarks` |
| Mozilla Firefox | `%APPDATA%\Mozilla\Firefox\Profiles\*` | `places.sqlite` |
| **搜狗高速浏览器** | `%LOCALAPPDATA%\Sogou\SogouExplorer\User Data`（旧版为 `%LOCALAPPDATA%\SogouExplorer\User Data`） | **`Bookmarks_01`**（QBCI 加密） |
| QQ 浏览器 | `%LOCALAPPDATA%\Tencent\QQBrowser\User Data` | `Bookmarks`（可能加密） |
| 360 安全浏览器 | `%LOCALAPPDATA%\360Chrome\Chrome\User Data` | `Bookmarks` / `360sefav` |
| 豆包 / 夸克 | `%LOCALAPPDATA%\Doubao\User Data`、`...\QuarkCloudDrive\User Data` | `Bookmarks` |

> 搜狗的书签文件名是 `Bookmarks_01`（不是 `Bookmarks`），且内容为 `QBCI01` 私有加密格式。
> 本软件能识别并提示，但暂不支持解密；可先用搜狗自带「导出收藏夹」导出 HTML，
> 再用本软件「导入 HTML」加入（含勾选部分导入）。

## 目录结构

```
main.py                 主窗口（扫描/读取/树编辑/校验/导入导出/备份/主题）
core/model.py           书签树模型（合并、克隆、统计、时间戳）
core/browsers.py        浏览器适配 + 扫描 + 读写
core/html_io.py         HTML 书签解析 / 生成 / 选择性过滤
core/secure.py          加密书签：可插拔 Codec + 诊断
core/validate.py        链接有效性并发校验
core/paths.py           运行期路径（源码 / 打包两态兼容）
ui/theme.py             浅色 / 暗色双调色板 + 全局样式表（控件图形按主题注入）
ui/dialogs.py           勾选导入 / 手动添加 / 二次确认 / 备份恢复 对话框
tools/                  自检与诊断脚本、图标与控件图形生成、离线依赖下载器
assets/app.ico          程序图标（exe 用）
assets/icon_*.png       标题栏图标
assets/controls/        单选 / 复选控件图形（24 个 SVG，浅色/暗色 × 状态）
assets/version_info.txt exe 版本信息资源
docs/                   发布流程、代码分析报告与 README 截图（screenshots/）
libs/                   内置 PyQt6（离线可用）
dist/                   打包产物：目录版
dist_onefile/           打包产物：单文件版
build_exe.bat           一键打包（目录版）
build_exe.spec          目录版 PyInstaller 配置
build_onefile.spec      单文件版 PyInstaller 配置
backups/                自动备份（运行时生成）
```

## 安全说明

* 任何写入（导入 / 清空 / 编辑保存 / 从备份恢复）都会**先自动备份**目标文件到 `backups/`。
* 加密内核解密结果必须通过"是否为合法书签 JSON"校验才会被采用，解不出来就只提示、不动文件。
* `--demo` 模式（README 截图与演示）只用**合成示例数据**：不枚举注册表、不打开任何书签文件。
* 自检脚本 `check_write.py` / `check_gui.py` / `check_fixes.py` 全程只操作**合成副本**，
  不修改真实浏览器数据。
