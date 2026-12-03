# 拾言 · Wordkeep Qt

独立的 PySide6 Qt Quick 桌面客户端，沿用拾言的双栏工作台、浅灰绿配色和年度回顾排版。
客户端使用 `PySide6-Essentials`，直接导入 `wordkeep_backend`，
在后台运行分析和词云生成。词频和年度关键词都通过共享后端的 `AnalysisRunner`
并行分析，任务完成后释放 ExecuTorch 子进程。分析批量指每个模型实例接收的句数。

## 启动

在本目录运行以下命令。项目使用 uv 管理的 Python 3.14.10。

```sh
uv sync --locked
uv pip install --no-deps --index-url https://download.pytorch.org/whl/cpu executorch==1.6.0
uv run --no-sync wordkeep-qt
```

第二条命令仅安装 ExecuTorch CPU 运行库。重新执行 `uv sync` 后，需要再执行
这条命令。应用默认从同一仓库的 `wordkeep-backend/data/hanlp` 加载模型资源。
如果该目录尚无 `executorch/encode.pte`，先在后端目录准备模型。

```sh
cd ../wordkeep-backend
uv sync --locked
uv run --no-project --managed-python packaging/build.py prepare
```

准备完成后回到本目录，运行 `uv run --no-sync wordkeep-qt`。

## macOS 安装包

在 macOS 26.0 或更新版本的 Apple Silicon Mac 上，先在仓库根目录运行 `npm ci`，再进入本目录。

```sh
uv sync --locked --group packaging
node packaging/dist.cjs
```

产物为 `dist/installer/wordkeep-qt-<版本>-mac-arm64.dmg`，打开后将应用拖入「应用程序」即可安装。
签名和公证沿用 Electron 打包的证书与 Apple 凭据。仅需生成 `.app` 时，可以运行
`uv run --no-sync python packaging/package.py freeze`。

关闭窗口后应用继续驻留，点击 Dock 图标会打开新的工作区，⌘Q 退出应用。标题栏显示导入的博文文件。
⌘+、⌘− 和 ⌘0 调整或恢复工作区和设置页的缩放。已打包的应用在「设置 → 应用维护」提供卸载入口。
确认卸载后，应用会被移到废纸篓，并在退出后清理共享的 Wordkeep 用户数据。

## Windows 安装包

在 Windows x64 的仓库根目录运行 `npm ci`，然后进入 `wordkeep-qt`。

```powershell
uv sync --locked --group packaging
uv run --no-sync python packaging/package.py dist --version 0.3.0
```

PyInstaller 将 Qt、QML、Python 后端和 ExecuTorch 打成一个应用目录。
构建脚本准备同版本的推理模型并复制到 `resources/wordkeep-backend/data/hanlp`。
NSIS 将应用目录制成 `dist/installer/wordkeep-qt-<版本>-win-x64.exe`。
安装器继续使用 `com.replica42.wordkeep` 和 `wordkeep-app.exe`，升级时沿用原来的安装目录。
配置 `WIN_CSC_LINK` 和 `WIN_CSC_KEY_PASSWORD` 后，electron-builder 会签署安装器。
GitHub Actions 的 **Build installers** 为 Windows 和 macOS 分别构建 Electron 和 Qt 安装包。

Qt 与 Electron 共用 `%APPDATA%\Wordkeep\config.json` 和 `wordlists\` 内的个人词典、停用词。
应用继承分析批量、最少出现次数、日志级别、外部词表文件和分栏比例。
Qt 在同一目录的 `settings.ini` 保存窗口尺寸，也会在首次显示相应面板时转换旧 Qt 的分栏状态。
已发布的旧 Electron 版把分栏保存在 Chromium 中，需先运行一次新版 Electron 将比例写入共享配置。
模型始终来自安装包，旧配置中的 `hanlp_home` 仅保留给旧版读取。

## 界面结构

- `src/wordkeep_qt/qml/` 包含工作台、词云、年度回顾、设置、分享卡和文件对话框。共用的颜色、字号和尺寸定义在 `Theme.qml`。
- `controller.py` 向 QML 暴露工作台状态和操作。分页和筛选、词云参数、年度统计、个人词典与设置分别在对应的 Python 模块处理。

发行时从 `wordkeep_qt/qml/Main.qml` 加载界面，QML 文件和素材随 Python wheel 一起分发。

在本目录可运行 `uv run --no-sync python -m unittest discover -s tests`，
检查 QML 工作台、导入和设置交互。

## 已接入的功能

- 左栏导入 JSONL 或 NDJSON，按日期筛选并分页浏览博文。分析后可以搜索、排序词频，查看高亮例句并把词加入词表。
- 右栏调整字体、配色、画布及蒙版，按适应窗口、100% 或 50% 缩放，导出 PNG。参数变化后会标记旧预览。
- 年度回顾展示本年的日历热力图、发博时钟和关键词。选择图表数据或关键词原文时会联动左栏，也可以预览及导出分享卡。
- 在工作区内切换分析设置、个人词典、停用词及应用维护。设置支持修改日志级别、重置面板布局和打开应用数据目录。

工具栏使用现有项目中的 Remix Icon 图标。分享卡和应用图标使用 Wordkeep 原有素材。
