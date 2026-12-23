# Python 分层与分包规范

适用范围为 [src/wordkeep](../src/wordkeep/) 下的桌面界面、本机 MCP 接入层和四个核心层。先按职责确定层，再按调用方需要的能力确定子包。每个工作台用一份 `Workspace` 保存业务状态，通过 `WorkbenchAPI` 接收命令、提供查询和变更通知。

## 代码放在哪里

| 层 | 负责的工作 | 子包 |
| --- | --- | --- |
| [qt](../src/wordkeep/qt/__init__.py) | 启动桌面应用，管理窗口、系统交互、界面绑定和预览 | `shell`、`viewmodels`、`adapters` |
| [agent](../src/wordkeep/agent/__init__.py) | 分发技能和插件，校验本机请求的目标、来源和工具参数，通过 MCP 调用当前工作台 | `connection`、`tools`、`access`、`plugins` |
| [application](../src/wordkeep/application/__init__.py) | 组织一次用户操作，协调文件、计算、确认和结果提交 | `workbench`、`sources`、`analysis`、`cloud`、`settings`、`tasks` |
| [domain](../src/wordkeep/domain/__init__.py) | 定义业务规则，维护当前状态、版本和结果有效性 | `workspace`、`sources`、`analysis`、`cloud`、`wordlists` |
| [engines](../src/wordkeep/engines/__init__.py) | 根据给定输入计算词频、布局和图像，管理计算所需的运行器 | `analysis`、`cloud` |
| [infrastructure](../src/wordkeep/infrastructure/__init__.py) | 解析外部格式，读写本地文件，提供系统资源和模型加载能力 | `imports`、`storage`、`system`、`models` |

### 同一功能的职责划分

| 功能 | 领域层 | 应用层 |
| --- | --- | --- |
| 工作台 | `workspace` 统一更新来源、时段、分析和成图版本 | `workbench` 组装命令、派生快照、检查操作条件、协调退出 |
| 原文 | `sources` 用 `Document` 保存正文、来源和可选时间，按文件来源和正文判重、筛选时段、计算年度统计 | `sources` 调用文件解析，组织导入清单、文件追加、移除与替换确认 |
| 分析 | `analysis` 定义请求和逐篇统计的复用条件 | `analysis` 按需补齐分词、汇总范围词频，核对输入后提交结果 |
| 词云 | `cloud` 推导画布与排版参数 | `cloud` 恢复排版、预览蒙版、生成、换色和导出图片 |
| 设置与词表 | `wordlists` 维护归属与词表快照，`analysis` 固定本次分析条件 | `settings` 读写偏好、处理词表保存冲突、同步分析条件 |

[导入解析器](../src/wordkeep/infrastructure/imports/__init__.py)从文件中提取正文和可选时间。[导入与查询](../src/wordkeep/application/sources/__init__.py)按文件组织清单，为每篇原文分配独立标识。[原文集合](../src/wordkeep/domain/sources/__init__.py)统一维护顺序、筛选和时间索引。[工作区](../src/wordkeep/domain/workspace/__init__.py)按原文标识保存统计，按有序原文校验分析请求。Qt 和 MCP 通过[工作台](../src/wordkeep/application/workbench/__init__.py)读取范围与计数，共用追加、筛选和逐篇移除操作。文件页和 MCP 的 `list_files` 通过 `WorkbenchAPI.files()` 读取同一份清单，由 `Workspace.file_counts` 按 `DocumentOrigin.path` 汇总所有原文。整份移除时按来源版本确认，工作区一次性更新集合和分析结果。

`application.tasks` 管理任务号、进度、取消和结果投递。手动批量导入时，`sources` 保存待确认的清单，`tasks` 保留原任务号，用户勾选后提交。MCP 在发起本次导入时确认全部可用项，读取完成后直接提交。两条路径都核对来源版本，再一次性更新 `Workspace`。

正式生成词云或重新排版时，[词云调度器](../src/wordkeep/application/cloud/runner.py)从后台线程启动一次性进程，只传入词频、排版参数和蒙版。子进程返回 PNG 和布局，工作台核对版本后再接收。取消或关闭窗口时，调度器终止本次生成进程。分词与词云进程共用 `infrastructure.system.watch_parent_exit` 监听父进程退出。

词云引擎从 WordCloud 的 `layout_` 读取排版结果。首图沿用排版时由 Matplotlib 调色盘回调选出的颜色。正式成图和蒙版示例共用 [GlyphRenderer](../src/wordkeep/engines/cloud/glyphs.py)，通过 Pillow 按实际输出倍率绘制灰度字形、逐词着色并裁切。首次换色在工作台的后台线程准备字形，随后随当前成图复用。更换布局或清理缓存时释放字形。

词频表的改词操作一次提交一批词。存储层在同一把锁内核对两张表并写入，工作区同步保存后的词表。整表编辑时，`WordListEditor` 只保留当前页的输入，保存后回到只读，取消或离开时丢弃输入。文件已更改时保留编辑内容，提示重新加载后再编辑。保存和分析是两个独立命令。

`Workspace` 只展示当前范围的分析和成图。追加或移除后，主分析按范围和有序原文核对词频与成图，年度分析按回顾年份和该年有序原文独立核对关键词。输入未变的结果继续使用。来源版本仍然递增，旧任务的回调和携带旧版本的写入或导出请求会被拒绝。

[分词引擎](../src/wordkeep/engines/analysis/__init__.py)跨篇批量标注，按原文保存词语、次数和识别来源。主词频与年度关键词共用工作区的一份逐篇统计。计算时保留每篇的单次词，汇总时再应用最少出现次数。追加后只对待分析的原文运行模型，移除时释放对应条目。替换全部、修改生效词条或改变分词条件时清空统计。主动清理缓存会保留当前展示的词频和成图。

切换分析范围保留年度任务、年度结果和逐篇统计，切换回顾年份保留主分析结果。已覆盖的时段在后台自动汇总，新的时段选择会取代旧汇总。范围内还有待分析的原文时，点击分析后一次提交新增统计和完整结果。仅调整排版时保留词频，单独换色时将原布局交给本次换色任务。

词频查询默认使用引擎按出现次数降序给出的结果。界面把临时排序作为查询参数传入，搜索、排序和分页均为只读操作。预览比例、分栏宽度和蒙版编辑草稿由界面在当前窗口内维护。工作区只恢复普通排版和已应用的文字蒙版。

## 分包和公开入口

1. 层根目录的 `__init__.py` 说明本层职责和子包导航。桌面端另有组合入口 `qt/bootstrap.py`，负责配置平台和日志、启动事件循环。`wordkeep.application` 同时导出宿主使用的工作台接口。
2. 一组可以独立描述输入、输出和调用方式的能力放在同一个子包。子包内按职责拆文件。随同一对象一起变化的小类型就近放置，例如 `Revision` 与 `Workspace` 同在 [state.py](../src/wordkeep/domain/workspace/state.py)，预览缓存与预览函数同在 [preview.py](../src/wordkeep/application/cloud/preview.py)。
3. 子包在 `__init__.py` 中用中文说明用途、主要入参、返回值和关键约束，用 `__all__` 列出公开名称。
4. 统一使用绝对导入。项目内的模块路径从 `wordkeep` 开始，包括 `__init__.py` 中的导出、函数内的延迟导入和类型检查分支。跨包从公开入口导入，包内可以直接引用实现模块。
5. 新增功能先查现有子包。需要独立入口和依赖边界时再建子包，补齐入口文档、导出和测试。

跨包调用通过子包入口获取公开名称。

```python
from wordkeep.application import Preferences, WorkbenchAPI
from wordkeep.domain.sources import Document, DocumentOrigin, DocumentTime
from wordkeep.engines.analysis import AnalysisRunner
from wordkeep.infrastructure.imports import read_image
```

同一子包内，[timeline.py](../src/wordkeep/domain/sources/timeline.py) 直接从实现模块导入原文类型。

```python
from wordkeep.domain.sources.document import Document
```

## 桌面窗口

每个窗口通过一个 `WorkbenchAPI` 读写工作区。QML 把用户操作交给槽函数，工作台通过 `changed` 发送变化通知。视图按来源、时段、分析、布局和图片版本更新对应的控件。程序调用和鼠标操作共用同一份状态。年度图表再次点击选中的时段时，视图调用 `clear_period()`。程序通过 `set_period(kind, key, year=...)` 一次选择年份和时段，重复提交保持选中。

`Interaction` 将设置页和弹窗占用同步给工作台。分析设置与日志级别修改后，切页和退出共用保存确认。词表只在主动保存时处理移词与冲突确认。Qt 和 MCP 都通过 `set_analysis_settings` 修改最少出现次数。日期输入由 `WorkbenchAPI.edit_dates` 暂存，`Snapshot.date_draft` 只对当前来源有效。界面和命令共用 `Snapshot.unavailable` 判断操作条件。跨入口写入和导出可传 `expected=snapshot.version`，工作台在同一次调用中核对实例、内容修订及回顾选择。任务号也包含工作台实例标识，确认和取消时原样传回。

`Dispatcher.post` 把后台结果投递回 Qt 所属线程。文字蒙版只在点击预览时试排，确认应用后才进入工作区。分享卡使用领域层的统计与摘句校验，由 Qt 完成字体测量和绘制。

### 蒙版预览的调度与关闭

[CloudStudio](../src/wordkeep/qt/viewmodels/studio.py) 从同一份工作台快照响应窗口和 MCP 的操作。文字试排独享线程。应用蒙版后，画布先展示轮廓，再用内置词生成配色示例。

- **排版**。蒙版内容、首选字体和候选字体决定布局。缓存未命中时，[排版进程](../src/wordkeep/application/cloud/sample_process.py)独立计算布局和灰度字形。更换蒙版或字体后，旧进程退出与新排版可以重叠。最多同时占用两个排版名额，名额用完时只保留最新一次待执行请求。
- **换色**。排版中更换调色盘只更新目标颜色。排版完成后，窗口核对请求身份和布局输入，再接收缓存。着色在后台线程进行，连续换色合并为最后一次待绘制请求。
- **交付**。[预览调度器](../src/wordkeep/qt/adapters/background.py)为每次提交创建独立的取消事件，同时用它核对请求身份。旧结果及错误在窗口线程丢弃。移除蒙版、清理缓存或启动正式生成都会撤销相关请求。正式生成取消后，根据当前画布恢复示例或已有成图。
- **关闭**。每个进程独享通信管道，后台线程负责终止、等待退出和关闭句柄。窗口关闭时先撤销全部预览，前台任务和后台预览都结束后再关闭窗口。宿主在释放 Qt 投递器前回收工作线程。

## 依赖方向

`qt` 从应用层接收工作台接口，还可读取领域对象、引擎结果及系统资源。Qt 对象和 QML 绑定都留在桌面端。

`qt.viewmodels` 随窗口启停 [MCP 服务](agent-integration.md)，向 `agent` 传入现有工作台、线程投递函数和可选字体与配色。`agent` 可以调用 `application`、`domain` 和 `infrastructure`。HTTP 请求在服务线程处理，读取与提交工作台命令都通过投递函数回到窗口线程。

`application` 可调用 `domain`、`engines` 和 `infrastructure`。`domain` 的跨层引用限于 `engines`。两个引擎各自独立，只有 `engines.analysis` 使用 `infrastructure.models` 与 `infrastructure.system`。`infrastructure` 的项目内依赖限于本层。

同层协作按下表单向进行。其余子包独立完成本包职责。跨功能流程由工作台协调。

| 发起调用的子包 | 可引用的同层子包 |
| --- | --- |
| `qt.bootstrap` | `shell` |
| `qt.shell` | `viewmodels`、`adapters` |
| `qt.viewmodels` | `adapters` |
| `agent.connection` | `tools`、`access` |
| `application.workbench` | `sources`、`analysis`、`cloud`、`settings`、`tasks` |
| `application.analysis` | `settings`、`tasks` |
| `application.sources`、`application.cloud` | `tasks` |
| `domain.workspace` | `sources`、`analysis`、`cloud`、`wordlists` |
| `domain.analysis` | `sources`、`wordlists` |
| `infrastructure.storage` | `system` |

## 变更验证

修改依赖边界时同步更新上表与[架构测试](../tests/architecture/test_dependencies.py)。Ruff 的 `TID252` 规则要求使用绝对导入。架构测试检查导入路径、目录、公开名称、依赖方向与包间循环。PySide6 与 shiboken6 的运行时导入集中在 `qt` 层。两个引擎各自独立。[桌面入口](../src/wordkeep/__main__.py)先调用 `multiprocessing.freeze_support()` 分流打包后的子进程，再调用 `qt.bootstrap.main`。

[模型工具](../tools/models/)和[桌面打包工具](../tools/bundle/)通过 `wordkeep.infrastructure.models` 公开接口读取推理规格和文件清单。应用运行时独立于 `tools/`。构建工具共用的路径和摘要函数由 [tools](../tools/__init__.py) 导出。

小型调用示例写成 doctest。模块行为放在对应层的测试中，跨功能的确认、取消和过期结果通过 [WorkbenchAPI 测试](../tests/application/workbench/) 验证。

```sh
uv run --no-sync python -m pytest -q tests/architecture src/wordkeep tools
uv run --no-sync python -m pytest -q
```
