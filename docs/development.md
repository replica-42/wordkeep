# 开发指南

所有命令都在仓库根目录运行。按[从源码运行](../README.md#从源码运行)初始化环境。开发和评审时遵循[分层与分包规范](architecture.md)与[视觉语言规约](visual-language.md)。提交前按[测试指南](testing.md)验证。

## 环境与启动

[根项目](../pyproject.toml)使用 `src` 布局，由 uv 以可编辑模式安装到 `.venv/`。默认依赖组 `desktop` 和 `dev` 包含 Qt、测试与检查工具，`packaging` 增加 PyInstaller。依赖版本由 `uv.lock` 锁定。日常同步使用 `uv sync --locked --inexact`。若执行了精确同步，按 README 重新安装 ExecuTorch CPU 运行库。

`uv run --no-sync python -m wordkeep` 运行[桌面入口](../src/wordkeep/__main__.py)。入口先处理子进程启动，再交给 [Qt 宿主](../src/wordkeep/qt/bootstrap.py)创建应用、加载 QML、打开工作台和记录日志。macOS 关闭窗口后应用驻留，点击 Dock 图标可以重新打开窗口，⌘Q 退出。

## Python 计算引擎

[模型准备脚本](../tools/models/prepare.py)按[资源清单](../resources/model-manifest.json)校验下载与解压结果。源文件在 `resources/hanlp/`，下载缓存在 `build/downloads/`。`model-export` 组的依赖单独安装到 `build/model-export-venv/`。更新[导出脚本](../tools/models/export.py)、模型清单、推理图规格或导出依赖后，重新运行以下命令。

```sh
uv run --no-sync python -m tools.models.prepare
```

准备脚本用平台、图规格、Python 版本、导出脚本、资源清单和锁定的导出依赖计算指纹。指纹和五个推理文件的摘要一致时直接复用。GitHub Actions 的[准备步骤](../.github/actions/prepare/action.yml)使用同一指纹查找缓存。

[AnalysisRunner](../src/wordkeep/engines/analysis/runner.py) 按句分批，负责并发、进度、取消和失败重试。使用 `AnalysisRunner(HanLPAnnotator)` 即可按需加载本地模型。两个入口都从 [wordkeep.engines.analysis](../src/wordkeep/engines/analysis/__init__.py) 导入。

## 工作台命令

每个工作台使用一个 [WorkbenchAPI](../src/wordkeep/application/__init__.py)。调用 `snapshot()` 查询当前范围、操作条件和任务状态，调用 `terms()` 分页读取有效词频。以下示例使用临时用户目录和一份本地文章。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from wordkeep.application import Preferences, Status, WorkbenchAPI

with TemporaryDirectory() as directory:
    root = Path(directory)
    source = root / "日记.txt"
    source.write_text("早上去图书馆。下午又去了图书馆。", encoding="utf-8")
    api = WorkbenchAPI(Preferences(root / "profile"))
    try:
        result = api.import_files([source])
        if result.status == Status.SUCCEEDED:
            result = api.analyze()
        if result.status != Status.SUCCEEDED:
            raise RuntimeError(result.error or result.reason)
        print(api.terms())
    finally:
        api.shutdown()
```

默认在调用线程执行。桌面宿主可传入 `dispatch` 将进度和完成回调排回工作台所属线程，通过 `api.changed.connect(callback)` 订阅变化。窗口操作遇到 `WAITING` 时，按 `reason` 处理文件清单、来源替换、整份移除或最后一篇原文的移除，沿用同一任务号。退出前调用 `request_close()` 取消运行中的任务并释放资源。

`api.terms()` 默认按出现次数降序返回词频，次数相同的词按词语升序排列。传入 `sort_by="document_count"` 可按篇数降序查询，传入 `ascending=True` 可改为升序。每次查询先筛选、再排序、最后分页，工作台只读取本次传入的排序参数。工作台通过命中标识回查原文，跳过例句采集。

从 `wordkeep.domain.wordlists` 导入 `Membership` 后，用 `api.update_word_list(["今天", "昨天"], Membership.STOPWORDS)` 批量保存停用词，导入前也可调用。词频表行内操作使用 `api.set_word_membership(words, target)`，要求当前分析有效。单个词可直接传字符串。目标也可以是个人词典（`DICTIONARY`）或普通词（`NORMAL`）。生效词条改变后，工作台清空词频、年度关键词和成图。调用 `api.analyze()` 按新词表分析当前范围。

`api.analyze()` 和 `api.analyze_year()` 优先复用有效结果。重复请求当前词频会保留已有成图。调用 `api.generate_cloud(force=True)` 可用当前词频更换布局。跨入口操作时记录 `version = api.snapshot().version`，它包含工作台修订号、回顾年份和图表选择。导出时调用 `api.export_png(path, expected=version)`。版本变化时返回 `REVISION_CHANGED` 并保留原文件。完整用例见[真实模型工作台测试](../tests/application/test_analysis_flow.py)和[任务与确认测试](../tests/application/workbench/)。

## 工作区与用户数据

[工作区](../src/wordkeep/domain/workspace/__init__.py)统一维护原文、分析时段、回顾年份、词表快照、分析结果和成图。[导入模块](../src/wordkeep/application/sources/__init__.py)将[本地文件](../src/wordkeep/infrastructure/imports/)解析得到的字段组装成按文件分组的导入清单，确认后再替换或追加。MCP 的 `import_files`、`remove_file` 和 `remove_article` 分别调用工作台的 `import_files`、`remove_file` 和 `remove_document`，只为本次调用传 `confirmed=True`。导入时通过 `on_batch` 收集本批跳过和失败的文件。传给分词引擎的每篇原文只包含标识和正文。

工作台通过 [`open_workspace(preferences)`](../src/wordkeep/application/workbench/__init__.py) 恢复排版和分析设置。[Preferences](../src/wordkeep/application/settings/__init__.py) 使用[系统用户目录](../src/wordkeep/infrastructure/system/paths.py)，Windows 为 `%APPDATA%\Wordkeep`，macOS 为 `~/Library/Application Support/Wordkeep`。开发和测试可传入临时目录隔离配置。分词运行器自行管理批次大小，旧版配置中的 `analysis.batch_size` 在下次保存分析设置时清除。

| 位置 | 重新启动后保留的内容 |
| --- | --- |
| `config.json` | 分析设置和日志级别 |
| `wordlists/` | 个人词典 `dict.txt` 和停用词 `stopwords.txt` |
| `workspace/` | 词云排版 `cloud.json` 和已应用的文字蒙版配方 `mask.json` |
| `agent.json` | 本机 MCP 服务开关和端口 |

Python 工作台的 `api.import_files(paths)` 默认走替换流程，传 `append=True` 追加文章和记录。MCP 的 `import_files` 默认追加，只有显式传入 `mode="replace"` 时替换全部。普通文章按来源与正文去重。记录文件按路径和行号跳过已在工作区的记录。用 `api.remove_document(key)` 按内部标识移除当前范围的原文，原文件保持不变。

文章和记录的日期均可选。Markdown 顶层 `date` 优先于文件名日期，JSONL 逐行提供日期。通过 `api.snapshot()` 读取 `dated_count` 和 `undated_count`。从 `wordkeep.domain.sources` 导入 `Scope` 后，可用 `api.set_scope(Scope.UNDATED)` 只选无日期原文，用 `api.set_scope(Scope.ALL)` 恢复全部。

每个工作区按 `Post.id` 在内存中保留逐篇统计，包括空篇和只出现一次的词。主词频和年度回顾共用统计，按请求中的原文顺序汇总。选定范围已有完整统计时自动汇总，尚有缺口时 `api.snapshot().missing_count` 给出待分词篇数，调用 `api.analyze()` 只补齐缺失部分。

移除原文时释放对应条目，替换全部、修改生效词表或清理缓存时释放整份索引。最少出现次数只参与范围汇总。后台任务使用不可变的逐篇条目，在工作台线程核对来源、分析条件和范围版本后统一提交。

重开窗口后重新导入原文。图片蒙版、预览比例、分栏比例、表头排序与未应用的蒙版文字只在当前窗口生效。

[CloudStudio](../src/wordkeep/qt/viewmodels/studio.py) 为当前窗口持有一份 [MaskLayoutCache](../src/wordkeep/application/cloud/preview.py)。蒙版内容、首选字体和候选字体共同决定能否复用布局与灰度字形。单独换色只重新绘制。

### 排查蒙版预览耗时

在「设置 → 应用维护」将日志级别设为「信息」并保存，复现操作后查看用户目录下的 `wordkeep.log`。默认的「警告」级别会记录耗时达到 1 秒的预览任务或阶段组。耗时单位为毫秒。

- `预览任务` 分别记录排队与后台计算时间。`resources` 加载字体和配色，`text` 试排文字，`example` 启动子进程准备示例布局和灰度字形，`paint` 使用当前配色绘制示例。
- `预览资源` 区分系统字体清单与调色盘加载。`文字蒙版` 记录字体加载、字号试排、单字蒙版和整图编码，启动时恢复文字蒙版也走这条路径。
- `配色示例` 记录布局缓存命中情况、字体覆盖检查和排版耗时。排版耗时包含 WordCloud 内部试排时的字体操作。
- `词云渲染` 记录蒙版示例和正式换色的字体加载、字形绘制、着色绘制与 PNG 编码耗时。字体加载只统计为已排好的词准备灰度字形时的加载。缓存命中后只需着色绘制与编码。

`预览任务` 的 CPU 时间来自桌面进程及对应的工作线程，排队单独计时。`example` 的实际耗时包括启动子进程、等待结果和回收进程。排查排版速度时，查看子进程回传的 `配色示例 缓存未命中`，该行的 CPU 时间只对应 `排版` 区间。

- `计算` 和 `排版` 使用 `perf_counter()` 记录实际经过的时间，包括等待。
- `线程CPU` 使用 `thread_time()` 记录执行本次工作的线程占用 CPU 的时间。它与实际耗时接近时，这个线程在大部分时间里都在使用 CPU。
- `进程CPU` 使用 `process_time()` 累计该行所属进程各线程的 CPU 时间，包含同时运行的其他任务。用它除以同一行的实际耗时，可估算这段时间内整个进程平均用了多少个逻辑核心。

## 基础设施

[基础设施](../src/wordkeep/infrastructure/__init__.py)按对外能力分包。调用方从子包的公开入口导入，例如 `from wordkeep.infrastructure.imports import read_image`。各包的 `__init__.py` 说明输入、输出和使用方式。

| 子包 | 职责 |
| --- | --- |
| [imports](../src/wordkeep/infrastructure/imports/__init__.py) | 解析用户选择的记录、文章、压缩包和图片 |
| [storage](../src/wordkeep/infrastructure/storage/__init__.py) | 读写配置、词表、工作区分区和字体目录缓存，提供文件锁和原子写入 |
| [system](../src/wordkeep/infrastructure/system/__init__.py) | 定位用户目录、发现和匹配系统字体、查询可用内存 |
| [models](../src/wordkeep/infrastructure/models/__init__.py) | 定位模型文件、校验资源清单、加载推理图和分词器 |

例如，`system` 扫描字体并查询目录修改时间，`storage` 据此判断字体缓存是否需要刷新。

## Agent 插件与技能

[插件包](../src/wordkeep/agent/plugins/)内的 [SKILL.md](../src/wordkeep/agent/plugins/skills/wordkeep/SKILL.md) 由两套插件和独立技能共用。修改工作流时更新这份文件，参数定义由 MCP 工具提供。客户端的清单和传输格式放在 [templates](../src/wordkeep/agent/plugins/templates/) 中。两套模板均使用默认本机地址。

Python 包和 PyInstaller 应用均从同一目录读取资源。`Package(kind).build(version)` 按目标格式写入应用版本，保留模板的默认地址。窗口导出插件时传入 `url`，与复制的配置和安装指令共用当前端口。可用以下命令从仓库生成三个安装包。

```sh
uv run --no-sync python - <<'PY'
from pathlib import Path
from wordkeep.agent.plugins import Package
from wordkeep.qt.adapters import app_version

folder = Path("dist/plugins")
folder.mkdir(parents=True, exist_ok=True)
version = app_version()
for package in Package:
    (folder / package.filename(version)).write_bytes(package.build(version))
PY
```

## 代码说明与测试

[Python 分层与分包规范](architecture.md)说明桌面端、Agent 接入层和四个核心层的职责、子包划分和公开入口。[架构测试](../tests/architecture/test_dependencies.py)检查目录结构、公开名称、依赖方向和包间循环。

使用中文编写文档字符串和注释。文档字符串遵循 PEP 257，首句概括用途，按需补充参数约束、返回值、异常及调用示例。注释重点解释实现原因，例如区间的计量单位、重试时如何保留已完成的批次。Ruff 按 Google 风格检查文档字符串，保留中文句末标点。

适合用少量输入展示的行为，直接在文档字符串中写 `>>>` 示例。根目录的 pytest 默认运行 `tests/` 下的测试和 `src/wordkeep/`、`tools/` 下的 doctest。单独验证示例时运行 `uv run --no-sync python -m pytest -q src/wordkeep tools`，无需准备分词模型。

## 构建桌面应用

在 macOS 26 及以上的 Apple Silicon Mac 或 Windows x64 上分别构建。Windows 需要将 NSIS 的 `makensis.exe` 加入 `PATH`。完成开发环境初始化后执行以下命令。

```sh
uv sync --locked --inexact --group packaging
uv run --no-sync python -m tools.bundle dist
```

将 `dist` 换成 `freeze` 可以只生成应用。默认版本来自 `pyproject.toml`，可用 `--version 1.2.3-rc.1` 指定。应用和安装包共用该版本。

| 平台 | 应用 | 安装包 |
| --- | --- | --- |
| macOS | `dist/wordkeep-app.app` | `dist/installer/wordkeep-qt-<版本>-mac-arm64.dmg` |
| Windows | `dist/wordkeep-app/wordkeep-app.exe` | `dist/installer/wordkeep-qt-<版本>-win-x64.exe` |

[构建脚本](../tools/bundle/)调用 [PyInstaller 配置](../tools/bundle/wordkeep.spec)，从与开发环境相同的入口收集运行库、QML、图标、阅读字体、技能、插件模板和版本文件。推理图、分词器、字符映射和标签按[模型清单接口](../src/wordkeep/infrastructure/models/__init__.py)打包。许可目录里的 `packages.json` 列出实际随包的 Python 依赖及对应的许可文本。

更新阅读字体时，使用 [Adobe 发布的简体中文可变 TTF](https://github.com/adobe-fonts/source-han-serif/tree/release/Variable/TTF/Subset)，替换 [assets/fonts](../src/wordkeep/qt/assets/fonts) 下的原始文件。同步核对[许可原文](../resources/licenses/SourceHanSerifCN-OFL.txt)、[许可来源和校验值](../resources/licenses/sources.json)以及[第三方声明](../resources/licenses/THIRD_PARTY_NOTICES.md)中的版本。桌面应用在「设置 → 关于 → 开源许可」提供离线查阅。

Windows 使用 [NSIS](../tools/bundle/installer.nsi)，沿用原安装目录、注册表标识和卸载入口。配置 `WIN_CSC_LINK` 后，构建脚本会签名应用、卸载程序和安装包。macOS 默认使用临时签名。配置 Developer ID 后对应用和 DMG 签名，公证凭据齐全时再提交公证并装订票据。

## 发布版本

1. 在 `pyproject.toml` 更新项目版本，运行 `uv lock` 并核对 `uv.lock`。在 [release-notes](../release-notes/) 中添加与标签同名的 Markdown 文件，可参考 [Alpha 3 更新说明](../release-notes/v1.0.0-alpha.3.md)。
2. 提交版本变更，给发布提交打上 `v<版本>` 标签。推送标签会触发[构建工作流](../.github/workflows/build.yml)。Windows 和 macOS 构建均成功后，工作流读取对应的更新说明并把 EXE 和 DMG 上传至 GitHub Releases。标签中含 `-` 时标为预发布版。
3. 手动运行工作流可单独验证构建。为已有版本补发 DMG 时填写 `macos_qt_release_tag`，工作流会先对照标签检查源码、资源、打包脚本、锁文件和项目许可。
