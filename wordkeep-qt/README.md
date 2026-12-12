# 拾言 · Wordkeep Qt

独立的 PySide6 Qt Quick 桌面客户端，沿用拾言的双栏工作台、浅灰绿配色和年度回顾排版。
客户端使用 `PySide6-Essentials`，直接导入 `wordkeep_backend`，
在后台运行分析和词云生成。词频和年度关键词都通过共享后端的 `AnalysisRunner`
并行分析，任务完成后释放 ExecuTorch 子进程。「每批处理句数」指每个模型实例一次接收的句数。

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

在 macOS 26.0 或更新版本的 Apple Silicon Mac 上，在本目录运行以下命令。

```sh
uv sync --locked --group packaging
uv run --no-sync python packaging/package.py dist
```

产物为 `dist/installer/wordkeep-qt-<版本>-mac-arm64.dmg`，打开后将应用拖入「应用程序」即可安装。
仅需生成 `.app` 时，可以运行
`uv run --no-sync python packaging/package.py freeze`。

关闭窗口后应用继续驻留，点击 Dock 图标会打开新的工作区，⌘Q 退出应用。标题栏显示导入的博文文件。
已打包的应用在「设置 → 应用维护」提供卸载入口。
确认卸载后，应用会被移到废纸篓，并在退出后清理共享的 Wordkeep 用户数据。

## Windows 安装包

在 Windows x64 上安装 NSIS 并将 `makensis.exe` 加入 `PATH`，然后在本目录运行以下命令。

```powershell
uv sync --locked --group packaging
uv run --no-sync python packaging/package.py dist
```

PyInstaller 将 Qt、QML、Python 后端和 ExecuTorch 打成一个应用目录。
构建脚本准备同版本的推理模型并复制到 `resources/wordkeep-backend/data/hanlp`。
NSIS 将应用目录制成 `dist/installer/wordkeep-qt-<版本>-win-x64.exe`。
安装器沿用现有的安装记录和 `wordkeep-app.exe`，升级时继续使用原安装目录。

Windows 用户数据位于 `%APPDATA%\Wordkeep`，macOS 用户数据位于 `~/Library/Application Support/Wordkeep`。
应用从 `config.json` 读取最少出现次数、每批处理句数、日志级别和分栏比例。
个人词典和停用词固定使用用户数据目录下的 `wordlists/dict.txt` 和 `wordlists/stopwords.txt`。旧版配置的词表路径会被忽略，保存分析设置时清除这两个字段。
Qt 在同一目录的 `settings.ini` 保存窗口尺寸，并在首次显示相应面板时转换旧 Qt 的分栏状态。

## 签名与发布

- macOS 使用 `CSC_LINK` 和 `CSC_KEY_PASSWORD` 导入 Developer ID Application 证书并签署应用和 DMG。也可通过 `WORDKEEP_CODESIGN_IDENTITY` 选择钥匙串中的身份。配置 `APPLE_ID`、`APPLE_APP_SPECIFIC_PASSWORD` 和 `APPLE_TEAM_ID` 后，构建会提交 DMG 公证并附上票据。
- Windows 使用 `WIN_CSC_LINK` 和 `WIN_CSC_KEY_PASSWORD`，通过 Windows SDK 的 SignTool 签署应用、安装器和卸载器。
- 两个平台的证书均支持本地 PFX/P12 路径、HTTPS 地址或 Base64 内容。

本地构建默认读取 `pyproject.toml` 的应用版本，可用 `--version 0.4.1` 指定版本。
推送 `v` 开头的版本 tag 后，GitHub Actions 的 **Build installers** 使用 tag 中的版本号构建 Qt DMG 和 EXE，并将它们上传到对应的 GitHub Release。发布说明读取 `release-notes/<tag>.md`。
手动运行时可下载工作流产物。填写 `macos_qt_release_tag` 可为与当前构建源码一致的已发布 tag 补充 macOS DMG。

## 界面结构

界面开发、改版和验收遵循[拾言视觉语言规约](../docs/visual-language.md)。

- `src/wordkeep_qt/qml/` 包含工作台、词云、年度回顾、设置、分享卡和文件对话框。共用的颜色、字号和尺寸定义在 `Theme.qml`。
- `controller.py` 协调工作台、原文阅读和设置。QML 通过 `controller.studio` 操作词云，通过 `controller.settings` 编辑设置。
- `posts.py` 解析博文，按记录中的本地日期和时间倒序排列。`timeline.py` 分别维护分析范围和回顾年份，年度统计由 `annual.py` 计算。
- `analysis.py` 管理分析配置、词表、结果有效性和复用。`tables.py` 负责词频搜索、排序与分页。
- `word_lists.py` 统一读取和保存两份词表。每份快照保留原文用于冲突检查，同时提供个人词典优先、互不重叠的词集合，供界面和分析器共用。
- `word_edits.py` 管理词频表的暂存和撤销。`settings.py` 管理整份词表草稿。两个入口共用 `WordListStore` 和 `WordPrompt.qml` 的确认流程。
- `studio.py` 管理词云生成、蒙版预览和按字导出，排版参数由 `cloud.py` 管理。`exports.py` 为词云和分享卡提供图片访问和文件保存。
- `tasks.py` 调度后台任务，处理进度、取消和退出。状态栏根据任务、错误、短时反馈和 `studio.py` 的成图有效性决定当前提示。

每次导入从全部博文和文件内最新年份开始。图片蒙版在选择时读入内存，重新打开工作区后需要重新选择。工作区继续记忆排版选项、文字蒙版和预览比例。
同一次导入中，词频和年度回顾按实际参与分析的博文及其顺序复用结果，各自保留选择状态。
内存中最多缓存最近使用的 8 份结果。重新导入、更改分析配置或词表、点击「清理缓存」都会清空缓存。
点击「重新分析」会重新运行模型。取消或失败的任务保留上一次成功的结果。

保存词表时，`WordListStore` 在同一把文件锁内核对两份文件的原文，校验新内容，再逐个替换有变化的文件。第二份写入失败时会恢复第一份的原文。若磁盘内容已变，词频表保留暂存项并提示重新分析，设置页允许重新加载或确认覆盖。覆盖前会再次核对两份文件。

发行时从 `wordkeep_qt/qml/Main.qml` 加载界面，QML 文件和素材随 Python wheel 一起分发。

在本目录可运行 `uv run --no-sync python -m unittest discover -s tests`，
检查 QML 工作台、导入、结果复用和设置交互。拉取请求会通过
[`test.yml`](../.github/workflows/test.yml) 运行后端和 Qt 测试。

## 已接入的功能

- 点击导入或拖入一个 JSONL 或 NDJSON 文件。每行只需时间（`created_at` 或 `create_at`）和正文（`text` 或 `content`）。即使缺少 `id` 或出现重复 `id`，每行仍独立统计。分析后可以搜索、排序词频，查看高亮例句并把词加入词表。
- 左栏词频表显示出现次数和博文数，点博文数可阅读全部命中原文。分析出词后，右栏按画布比例预留词云预览区，有蒙版时显示配色示例。
- 编辑文字蒙版后，点「预览形状」确认轮廓，再点「应用蒙版」。蒙版配色示例使用内置样例词，正式成图按实际出现次数排版。单独切换配色会保留字词布局。生成后按适应窗口、100% 或 50% 查看词云，导出 PNG。
- 从词频列表暂存多个词，确认后一次重算。保留查询和阅读位置，并显示词频变化与上次成图。
- 分享卡支持在命中关键词的博文里选取原文摘句、显示发博日期、放大预览和导出 900 × 1350 px 的 PNG。
- 年度回顾展示日历热力图、发博时钟和关键词，支持预览及导出分享卡。点选月份、日期或小时会同步筛选左栏博文和词频分析范围，再点同一时段恢复全年。查看关键词原文时保留分析范围。
- 在工作区内切换分析设置、个人词典、停用词及应用维护。设置支持修改日志级别、重置面板布局和打开应用数据目录。

工具栏使用现有项目中的 Remix Icon 图标。分享卡和应用图标使用 Wordkeep 原有素材。
