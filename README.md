# 拾言 · Wordkeep

从聊天记录、日记或文章中提取词语，阅读原文，生成词云。

[阅读使用指南](docs/usage/Usage.md)，了解如何导入带日期的记录、批量追加或移除文章、生成和导出词云，以及查看年度回顾。

[用 AI 整理词云素材](docs/usage/LLM_USAGE.md)。复制指令给 AI 助手，它会根据原文是否带日期，选择 JSONL 或普通文章格式。

- [wordkeep-qt](wordkeep-qt/README.md) 提供 PySide6 Qt Quick 桌面客户端和 macOS、Windows 安装包构建入口。
- [wordkeep-backend](wordkeep-backend/README.md) 提供分词、词频统计和词云生成的 Python API，由 Qt 客户端直接调用。

## 开发

开发和评审桌面界面时，请遵循[视觉语言规约](docs/visual-language.md)。其中列出了字体、配色、布局、文案和状态反馈的维护约定。

### Python 计算引擎

在仓库根目录创建 Python 3.14.10 开发环境，安装 `src/wordkeep` 和分词所需的 CPU 运行库。

```sh
uv sync --locked --inexact
uv pip install --no-deps --index-url https://download.pytorch.org/whl/cpu executorch==1.6.0
```

后续同步用 `uv sync --locked --inexact` 保留单独安装的 ExecuTorch。[分词引擎](src/wordkeep/engines/analysis/)和[词云引擎](src/wordkeep/engines/cloud/)可在纯 Python 进程中独立运行。

首次准备模型时，在仓库根目录运行以下命令。准备脚本按[清单](resources/model-manifest.json)校验本地资源，按需下载和导出模型。导出环境位于 `build/model-export-venv/`，推理文件位于 `resources/hanlp/executorch/`。

```sh
uv run --no-sync python scripts/prepare_models.py
uv run --no-sync python -m pytest -q
```

[AnalysisRunner](src/wordkeep/engines/analysis/runner.py) 按句分批，负责并发、进度、取消和失败重试。使用 `AnalysisRunner(HanLPAnnotator)` 即可按需加载本地模型。两个入口都从 [wordkeep.engines.analysis](src/wordkeep/engines/analysis/__init__.py) 导入。

仅运行无需真实模型的测试可用 `uv run --no-sync python -m pytest -m "not integration"`。

### 工作台命令

每个工作台使用一个 [WorkbenchAPI](src/wordkeep/application/__init__.py)。调用 `snapshot()` 查询当前范围、操作条件和任务状态，调用 `terms()` 分页读取有效词频。以下示例使用临时用户目录和一份本地文章。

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

默认在调用线程执行。桌面宿主可传入 `dispatch` 将进度和完成回调排回工作台所属线程，通过 `api.changed.connect(callback)` 订阅变化。导入遇到 `WAITING` 时，按 `reason` 处理文章清单或来源替换，沿用同一任务号。退出前调用 `request_close()` 取消运行中的任务并释放资源。

`api.terms()` 默认按出现次数降序返回词频，次数相同的词按词语升序排列。传入 `sort_by="document_count"` 可按篇数降序查询，传入 `ascending=True` 可改为升序。每次查询先筛选、再排序、最后分页，工作台只读取本次传入的排序参数。工作台通过命中标识回查原文，跳过例句采集。

从 `wordkeep.domain.wordlists` 导入 `Membership` 后，调用 `api.set_word_membership(["今天", "昨天"], Membership.STOPWORDS)` 可一次保存一批停用词。单个词可直接传字符串。目标也可以是个人词典（`DICTIONARY`）或普通词（`NORMAL`）。生效词条改变后，工作台清空词频、年度关键词和成图。调用 `api.analyze()` 按新词表分析当前范围。

再次选择相同时段或请求已有结果会复用当前状态。显式重算和更换布局分别使用 `analyze(force=True)` 与 `generate_cloud(force=True)`。预览时记录 `version = api.revision`，导出时调用 `api.export_png(path, expected=version)`。版本变化时返回 `REVISION_CHANGED` 并保留原文件。完整用例见[真实模型工作台测试](tests/application/test_analysis_flow.py)和[任务与确认测试](tests/application/workbench/)。

### 工作区与用户数据

[工作区](src/wordkeep/domain/workspace/__init__.py)统一维护原文、分析时段、回顾年份、词表快照、分析结果和成图。[导入模块](src/wordkeep/application/sources/__init__.py)将[本地文件](src/wordkeep/infrastructure/imports/)解析得到的字段组装成有序记录或文章清单，调用方确认后再替换或追加。传给分词引擎的每篇原文只包含标识和正文。

工作台通过 [`open_workspace(preferences)`](src/wordkeep/application/workbench/__init__.py) 恢复排版和分析设置。[Preferences](src/wordkeep/application/settings/__init__.py) 默认使用桌面版用户目录。开发和测试时可传入临时目录，隔离 `config.json`、`wordlists/` 和 `workspace/`。

普通文章从文件导入。用 `api.import_files(paths, append=True)` 追加新文件。导入清单会标明已有文件及正文相同的副本，只允许选择新增文章。用 `api.remove_article(key)` 移除文章，原文件保持不变。需要使用修改后的文件时，先移除该篇再重新导入。

工作区独享最近八组分析结果，蒙版预览的布局缓存由应用层单独管理。跨会话恢复普通排版和已应用的文字蒙版。预览比例、分栏比例、表头排序与未应用的蒙版文字由界面临时维护。

### 基础设施

[基础设施](src/wordkeep/infrastructure/__init__.py)按对外能力分包。调用方从子包的公开入口导入，例如 `from wordkeep.infrastructure.imports import read_image`。各包的 `__init__.py` 说明输入、输出和使用方式。

| 子包 | 职责 |
| --- | --- |
| [imports](src/wordkeep/infrastructure/imports/__init__.py) | 解析用户选择的带日期记录、普通文章、压缩包和图片 |
| [storage](src/wordkeep/infrastructure/storage/__init__.py) | 读写配置、词表、工作区分区和字体目录缓存，提供文件锁和原子写入 |
| [system](src/wordkeep/infrastructure/system/__init__.py) | 定位用户目录、发现和匹配系统字体、查询可用内存 |
| [models](src/wordkeep/infrastructure/models/__init__.py) | 定位模型文件、校验资源清单、加载推理图和分词器 |

例如，`system` 扫描字体并查询目录修改时间，`storage` 据此判断字体缓存是否需要刷新。

### 代码说明与测试

[Python 分层与分包规范](docs/architecture.md)说明四个核心层的职责、子包划分和公开入口。[架构测试](tests/architecture/test_dependencies.py)检查目录结构、公开名称、依赖方向和包间循环。

使用中文编写文档字符串和注释。文档字符串遵循 PEP 257，首句概括用途，按需补充参数约束、返回值、异常及调用示例。注释重点解释实现原因，例如区间的计量单位、重试时如何保留已完成的批次。Ruff 按 Google 风格检查文档字符串，保留中文句末标点。

适合用少量输入展示的行为，直接在文档字符串中写 `>>>` 示例。根目录的 pytest 默认运行 `tests/` 下的测试和 `src/wordkeep/` 下的 doctest。单独验证示例时运行 `uv run --no-sync python -m pytest -q src/wordkeep`，无需准备分词模型。

### Qt 桌面客户端

在仓库根目录执行以下命令准备模型并启动 Qt 客户端。

```sh
uv sync --locked --project wordkeep-backend
uv run --no-project --managed-python wordkeep-backend/packaging/build.py prepare
cd wordkeep-qt
uv sync --locked
uv pip install --no-deps --index-url https://download.pytorch.org/whl/cpu executorch==1.6.0
uv run --no-sync wordkeep-qt
```

在仓库根目录执行以下命令启用提交检查。

```sh
uv run --locked --project wordkeep-backend pre-commit install
```

项目代码使用 [MIT 许可证](LICENSE)。依赖和模型许可见
[Qt 许可声明](wordkeep-qt/packaging/licenses/NOTICE.md)、
[图标许可声明](wordkeep-qt/packaging/Remix-Icon-NOTICE.txt)和
[后端声明](wordkeep-backend/packaging/THIRD_PARTY_NOTICES.md)。
