# 拾言 · Wordkeep

从聊天记录、日记或文章中提取词语，阅读原文，生成词云。

[阅读使用指南](docs/usage/Usage.md)，了解如何导入带日期的记录、粘贴或批量追加文章、生成和导出词云，以及查看年度回顾。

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

### 工作区与用户数据

[工作区](src/wordkeep/domain/workspace.py)统一维护原文、分析时段、回顾年份、词表草稿、分析结果和成图。[应用层](src/wordkeep/application/imports.py)将[本地文件](src/wordkeep/infrastructure/imports/)解析得到的字段组装成有序记录或文章清单，调用方确认后再替换或追加。传给分词引擎的每篇原文只包含标识和正文。

通过 [`open_workspace(preferences)`](src/wordkeep/application/workspace.py) 恢复排版和分析设置。[Preferences](src/wordkeep/application/preferences.py) 默认使用桌面版用户目录。开发和测试时可传入临时目录，隔离 `config.json`、`wordlists/` 和 `workspace/`。完整调用示例见[跨年记录与词表重算测试](tests/application/test_analysis_flow.py)。

工作区独享最近八组分析结果，蒙版预览的布局缓存由应用层单独管理。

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

[分层检查](tests/architecture/test_dependencies.py)覆盖直接导入、相对导入和延迟导入，检查跨包调用是否使用公开入口。基础设施只引用本层模块、标准库和第三方库。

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
