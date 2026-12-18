# 拾言 · Wordkeep Qt

独立的 PySide6 Qt Quick 桌面客户端，沿用拾言的双栏工作台、浅灰绿配色和年度回顾排版。
客户端使用 `PySide6-Essentials`，直接导入 `wordkeep_backend`，
在后台运行分析和词云生成。词频和年度关键词都通过共享后端的 `AnalysisRunner`
根据 CPU、可用内存和实际批次数决定并发数，任务完成后释放 ExecuTorch 子进程。
「每批处理句数」指每个模型实例一次接收的句数，默认 32 句。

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

关闭窗口后应用继续驻留，点击 Dock 图标会打开新的工作区，⌘Q 退出应用。标题栏显示导入的文件名。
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
后台任务失败时，`wordkeep.log` 记录任务名和异常堆栈。排查分词错误时可查看执行阶段、
已处理和总句数、并发数、每批句数，以及分析开始和报错时的可用内存（字节）。
分词时首次遇到内存分配错误，应用在同一个后台任务中重试一次，界面保留分析进度。
默认日志级别即可查看重试警告。重试仍失败时，界面会提示用户。

## 签名与发布

- macOS 使用 `CSC_LINK` 和 `CSC_KEY_PASSWORD` 导入 Developer ID Application 证书并签署应用和 DMG。也可通过 `WORDKEEP_CODESIGN_IDENTITY` 选择钥匙串中的身份。配置 `APPLE_ID`、`APPLE_APP_SPECIFIC_PASSWORD` 和 `APPLE_TEAM_ID` 后，构建会提交 DMG 公证并附上票据。
- Windows 使用 `WIN_CSC_LINK` 和 `WIN_CSC_KEY_PASSWORD`，通过 Windows SDK 的 SignTool 签署应用、安装器和卸载器。
- 两个平台的证书均支持本地 PFX/P12 路径、HTTPS 地址或 Base64 内容。

本地构建默认读取 `pyproject.toml` 的应用版本，可用 `--version 0.5.1` 指定版本。
推送 `v` 开头的版本 tag 后，GitHub Actions 的 **Build installers** 使用 tag 中的版本号构建 Qt DMG 和 EXE，并将它们上传到对应的 GitHub Release。发布说明读取 `release-notes/<tag>.md`。
手动运行时可下载工作流产物。填写 `macos_qt_release_tag` 可为与当前构建源码一致的已发布 tag 补充 macOS DMG。

## 界面结构

界面开发、改版和验收遵循[拾言视觉语言规约](../docs/visual-language.md)。

- `src/wordkeep_qt/qml/` 包含工作台、词云、年度回顾、设置、分享卡和文件对话框。共用的颜色、字号和尺寸定义在 `Theme.qml`。
- `controller.py` 协调工作台、原文阅读和设置。QML 通过 `controller.studio` 操作词云，通过 `controller.settings` 编辑设置。
- `posts.py` 解析带日期的记录，按本地日期和时间倒序排列。`timeline.py` 分别维护分析范围和回顾年份，年度统计由 `annual.py` 计算。
- `article_files.py` 在 Qt 的后台任务中遍历目录和 ZIP，提取 TXT、Markdown、Word 97–2003 DOC 和 DOCX 正文。Markdown 由 `markdown-it-py` 分析，DOC 由 `legacy-doc` 读取，DOCX 直接读取文档正文 XML。ZIP 按条目读取，原始文件保留在原处。
- `articles.py` 管理待确认清单、来源、重复检查结果、追加与替换、粘贴编辑和阅读。每个文件或每次粘贴对应一篇文章。集合或正文变动后，文章版本更新，清除旧词频和分析缓存，保留上次成图供对照。仅修改标题时保留分析结果。
- `analysis.py` 管理分析配置、词表、结果有效性和复用。`tables.py` 负责词频搜索、排序与分页。
- `word_lists.py` 统一读取和保存两份词表。每份快照保留原文用于冲突检查，同时提供个人词典优先、互不重叠的词集合，供界面和分析器共用。
- `word_edits.py` 管理词频表的暂存和撤销。`settings.py` 管理整份词表草稿。两个入口共用 `WordListStore` 和 `WordPrompt.qml` 的确认流程。
- `studio.py` 管理词云生成、蒙版预览和按字导出，排版参数由 `cloud.py` 管理。`exports.py` 为词云和分享卡提供图片访问和文件保存。
- `tasks.py` 调度后台任务，处理进度、取消和退出。状态栏根据任务、错误、短时反馈和 `studio.py` 的成图有效性决定当前提示。

导入带日期的记录时，默认选中全部记录，年度回顾显示文件中的最新年份。普通文章使用文章集合版本作为分析范围。两种来源都按顺序传入独立的 `Post(id, text)`，在整批文本上应用同一套分词和最少出现次数设置。通过 `post_ids` 找到全部命中原文，`example_post_ids` 标明例句出处。路径、格式和追加操作由 Qt 客户端处理。

图片蒙版在选择时读入内存，重新打开工作区后需要重新选择。工作区继续记忆排版选项、文字蒙版和预览比例。
同一次导入中，词频和年度回顾按实际参与分析的记录及其顺序复用结果，各自保留选择状态。
内存中最多缓存最近使用的 8 份结果。重新导入、更改分析配置或词表、点击「清理缓存」都会清空缓存。
点击「重新分析」会重新运行模型。取消或失败的任务保留上一次成功的结果。

保存词表时，`WordListStore` 在同一把文件锁内核对两份文件的原文，校验新内容，再逐个替换有变化的文件。第二份写入失败时会恢复第一份的原文。若磁盘内容已变，词频表保留暂存项并提示重新分析，设置页允许重新加载或确认覆盖。覆盖前会再次核对两份文件。

发行时从 `wordkeep_qt/qml/Main.qml` 加载界面，QML 文件和素材随 Python wheel 一起分发。

## 工作台业务接口

在工作台所属的 Qt 线程中，通过 [`workbench.api`](src/wordkeep_qt/api.py) 操作当前窗口。素材、分析、排版和成图由工作台原有模块持有。QML 的槽函数负责把点击手势转换成业务操作。

- `snapshot()` 返回只读快照。界面按钮和 Python 调用共用 `snapshot.unavailable(action)` 判断操作条件。`terms(query, offset=0, limit=50)` 按分析结果顺序查询当前词频，保留界面的筛选、排序、页码和阅读位置。
- `set_period("month", "3")` 选中当前回顾年份的三月，重复调用保持三月。界面再次点击三月会调用 `clear_period()` 回到全年。`analyze()` 和 `generate_cloud()` 复用有效结果，「重新分析」和「换个布局」按钮对应 `force=True`。
- 每个命令返回 [`Operation`](src/wordkeep_qt/operations.py)。先检查 `status`，命中缓存时操作已完成。后台任务通过 `changed` 通知状态变化，可用 `cancel(task_id)` 取消指定任务。导入进入 `WAITING` 时，用户在原有窗口确认或取消，同一个操作继续报告结果。
- 预览成图时保留 `snapshot.revision`。调用 `export_png(path, expected=revision)` 时，工作台核对素材、时段、分析、排版和成图。版本不匹配时返回 `REVISION_CHANGED`，目标文件保持原样。直接从界面导出时使用当前成图。

[工作台接口测试](tests/test_workbench_api.py)直接使用 Qt 事件循环，无需加载 QML 或分词模型。

在本目录可运行 `uv run --no-sync python -m unittest discover -s tests`，
检查 QML 工作台、导入、结果复用和设置交互。

创建或更新拉取请求、向 `master` 推送时，GitHub Actions 会运行
[`Test Wordkeep`](../.github/workflows/test.yml)。也可以在仓库的 Actions 页面选中
`Test Wordkeep`，点击 `Run workflow` 手动运行。工作流先用 Ruff 检查后端和 Qt 的
Python 代码与格式，用 mypy 严格检查后端源码，再准备模型并运行后端、Qt 常规和界面端到端测试。

## 界面端到端测试

[界面操作流程](tests/e2e/test_workflows.py)独立于常规测试。先按[启动](#启动)准备模型、ExecuTorch 和 Qt 环境，系统需要有可用的中文字体。以下命令在 `wordkeep-qt` 目录运行。

```sh
# 离屏运行全部流程
uv run --no-sync python -m unittest discover -s tests/e2e -v

# 在桌面显示操作，每次点击前停留 500 毫秒
WORDKEEP_E2E_VISIBLE=1 WORDKEEP_E2E_DELAY_MS=500 uv run --no-sync python -m unittest discover -s tests/e2e -v

# 只看换色和导出流程，同时保存各步骤截图
WORDKEEP_E2E_SCREENSHOTS=1 uv run --no-sync python -m unittest discover -s tests/e2e -v -k recolor
```

可见模式默认停留 350 毫秒。PowerShell 可先执行 `$env:WORDKEEP_E2E_VISIBLE = "1"`，再运行第一条命令。

| 用例筛选词 | 验证内容 |
| --- | --- |
| `import` | 导入 JSONL，选择年份，分析词频，核对命中原文和返回入口 |
| `preview_and_copy` | 展开文件类型说明，从首页预览和复制 AI 整理指令，核对正文、复制反馈与导入记录后的菜单入口 |
| `article_date_help` | 从粘贴编辑器和原文页打开日期说明，关闭后保留草稿、分析结果与成图 |
| `article` | 粘贴和追加、ZIP 长清单、重复项与损坏文件、跨篇统计、命中定位、成图有效性，以及普通文章与带日期的记录互相切换 |
| `docx` | 分别模拟单进程加载模型和启动进程池时内存分配失败，检查后台重试期间的界面状态、恢复后的词频和生成入口 |
| `recolor` | 换色保留排版，倍率变更与还原同步更新导出按钮，核对 PNG 尺寸和内容 |
| `python_commands` | Python 选月、分析、生成和换色，用户在窗口换布局后核对最新导出的 PNG |
| `text_mask` | 手动预览字形，修改后重新预览，应用蒙版，检查 ZIP 中的透明 PNG |
| `stopword` | 暂存停用词，确认保存并重算，核对磁盘词表、词频和上次成图，检查源文件保持原样 |
| `review` | 点选月份再恢复全年，滚动到年度关键词，阅读原文，核对带摘句的分享卡预览与导出图片 |
| `restart` | 修改两项分析设置并关闭窗口，在新 Python 进程里重新打开设置页核对保存值 |
| `about` | 从设置进入关于页，核对版本、支持链接、许可切换和关闭弹窗后的返回位置 |

[测试驱动](tests/e2e/ui.py)通过 `Desktop.open_window()` 加载正式工作台。每条流程使用独立的临时用户目录和虚构记录，复用系统字体扫描缓存。`QTest` 模拟点击和滚动，按键事件直接发给所点击的 Qt 控件。文件选择统一使用 Qt 对话框，由测试指定临时文件并确认，应用执行实际读取、分词、排版和保存。

失败时查看 `build/e2e/<用例名>/failure.log` 中的操作记录和异常堆栈，以及 `failure.png` 中的窗口现场。设置 `WORDKEEP_E2E_ARTIFACTS` 可指定输出目录。GitHub Actions 在 macOS 上离屏运行，失败时上传 `wordkeep-qt-e2e`，保留 7 天。

## 已接入的功能

- 点击导入或拖入一个 JSONL 或 NDJSON 文件。每行只需时间（`created_at` 或 `create_at`）和正文（`text` 或 `content`）。即使缺少 `id` 或出现重复 `id`，每行仍独立统计。分析后可以搜索、排序词频，查看高亮例句并把词加入词表。
- 带日期的记录在词频表中显示出现次数和记录数，点记录数可阅读全部命中原文。分析出词后，右栏按画布比例预留词云预览区，有蒙版时显示配色示例。
- 编辑文字蒙版后，点「预览形状」确认轮廓，再点「应用蒙版」。蒙版配色示例使用内置样例词，正式成图按实际出现次数排版。单独切换配色会保留字词布局。生成后按适应窗口、100% 或 50% 查看词云，导出 PNG。
- 从词频列表暂存多个词，确认后一次重算。保留查询和阅读位置，并显示词频变化与上次成图。
- 分享卡支持在包含关键词的记录里选取摘句、显示原文日期、放大预览和导出 900 × 1350 px 的 PNG。
- 年度回顾展示日历热力图和年度关键词。有具体时间的记录还会按小时统计，显示 24 小时分布图。点选月份、日期或小时会同步筛选左栏记录和词频分析范围，再点同一时段恢复全年。查看关键词原文时保留分析范围。
- 在工作区内切换分析设置、个人词典、停用词及应用维护。设置支持修改日志级别、重置面板布局和打开应用数据目录。

工具栏使用现有项目中的 Remix Icon 图标。分享卡和应用图标使用 Wordkeep 原有素材。
