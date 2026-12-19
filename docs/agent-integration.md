# 拾言的 Agent 接入设计

[连接方法与工具参数](usage/MCP.md) · [分层与分包规范](architecture.md)

## 共用工作台

**人和 Agent 操作同一个工作台。** Agent 选中三月并分析，用户能在 Qt 界面看到三月的原文、分词进度和词频。用户手动换色后，让 Agent「导出这一版」，导出的就是界面上这张图。

应用只维护一份工作台业务状态。沿用 MVVM 的思路，由 [工作台](../src/wordkeep/application/workbench/__init__.py)和它管理的模块持有素材、分析范围、词表快照、分析结果、排版、成图和任务状态。QML 绑定这些状态，MCP 查询同一份状态并提交操作。

分析缓存、模型和任务队列都由桌面端管理。Agent 断开后，用户可在原处继续操作。

## 交互约定

- **按目标操作。** Agent 连续两次要求「分析范围设为三月」，范围仍是三月。界面保留再次点击三月回到全年的手势。
- **用户可以随时接手。** 分析、生成和取消沿用工作台流程。Agent 按用户意图确认自己发起的导入、替换和移除。窗口已有的手动确认由用户处理。读取词频等查询保留用户的选中项和阅读位置。
- **以当前界面为准。** 用户在 Agent 预览后又换了素材或排版，针对旧预览的导出返回 `revision_changed`。

## 传输选型与生命周期

首版采用**本机 Streamable HTTP**。服务在拾言进程内运行，默认随工作台窗口启动和关闭。Agent 连接时直接使用当前工作台，断开后用户可以继续操作。

```text
Agent 宿主 ── HTTP /mcp ── wordkeep.agent ── Qt 线程投递 ──┐
                                                        ├── WorkbenchAPI ── Workspace / TaskRunner
                                      QML ↔ ViewModel ──┘
```

### 连接与文件访问

- 服务默认启用，采用 [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)，只监听 `127.0.0.1`，默认端口为 `17942`。本机客户端直连 `/mcp`。服务校验 `Host`，请求带有 `Origin` 时校验来源与监听地址一致。
- 「设置 → Agent 连接」即时保存开关和端口。首次启动使用默认值，旧版 `agent.json` 自动保留开关并更新为 `enabled` 和 `port` 两项。切换端口只重启本窗口的服务，复制配置、安装指令和导出插件共用已保存的地址。
- 后台线程绑定端口。端口已占用时，工作台照常打开，状态栏提供「更换端口」入口。Windows 多开时各窗口拥有独立工作台，已监听的窗口继续使用原端口。
- 随[工作台窗口](../src/wordkeep/qt/shell/desktop.py)启停。最小化时继续服务。退出确认期间限制写操作，取消退出时恢复。确认关闭后停止接收请求，解除绑定，再释放工作台。macOS 从 Dock 重开会创建新工作台，必须重新读取状态。旧请求不能作用于新窗口。
- Agent 使用本机绝对路径指定原文、蒙版和导出位置，应用按当前用户的文件权限执行。导出只创建新文件，同名时返回冲突。工作台为空或用户明确要求替换时使用默认的 `replace`。保留已有素材时显式传 `mode="append"`，普通文章按来源和正文去重，记录按实际路径与行号跳过已有行。

### 模块职责

| 位置 | 职责 |
| --- | --- |
| [wordkeep.agent](../src/wordkeep/agent/__init__.py) | 定义工具、协议转换、HTTP 服务和请求来源校验。按工具清单调用工作台公开能力。协议处理与 Qt 事件循环分开执行。 |
| [qt.viewmodels](../src/wordkeep/qt/viewmodels/agent.py)、`qt.adapters` | 随窗口启停服务，绑定现有 [WorkbenchAPI](../src/wordkeep/application/workbench/api.py) 和 [Dispatcher.post](../src/wordkeep/qt/adapters/dispatch.py)。查询、版本校验和提交均在工作台所属线程完成。 |
| `application` | 给 Qt 和 Agent 提供同一套操作条件、查询和业务命令。通过[任务快照和命令结果](../src/wordkeep/application/tasks/operations.py)读取进度和执行结果，由 `api.changed` 驱动界面刷新。 |

沿用[分层规范](architecture.md)。MCP SDK 和 HTTP 依赖限定在接入层。后台计算继续走工作台已有的任务执行器。

## 首版工具

[工具注册表](../src/wordkeep/agent/tools/arguments.py)提供 19 个工具，参数模型同时用于客户端发现和运行时校验。

| 工具 | 输入和效果 |
| --- | --- |
| `get_state` | 返回版本、来源类型与数量、年份和范围、分析设置与状态、空结果提示、工作台错误、词表摘要、排版与已应用的蒙版、成图、任务及操作受限原因。可按需附带配色和字体选项。默认省略正文和完整路径。 |
| `import_files` | 路径数组可以混选普通文章与记录文件。一次导入全部有效项并返回 `imported_count`、`skipped_files`、`failed_files` 和 `scan_skipped`。追加保留选中范围，返回 `outside_scope_count`。 |
| `list_files` | 分页返回整个工作区的文件清单。Qt 与 MCP 调用同一个 `WorkbenchAPI.files()`，按文件名和路径排序，计入筛选范围外的篇数。 |
| `remove_file` | 按 `list_files` 返回的绝对路径和版本直接移除来源。同一压缩包中的成员统一移除。 |
| `remove_article` | 按 `search_documents` 返回的 `document_id` 移除当前范围内的一篇文章或一条记录，保留磁盘文件。移除最后一篇后工作区清空。 |
| `set_scope` | `all` 包括无日期原文，`undated` 只选无日期。全年、月份、日期和起止日期只筛选带日期的原文，小时筛选还要求有具体时刻。月和小时显式指定年份，日期范围包含首尾两天。 |
| `set_analysis_settings` | 保存正整数 `min_occurrences`，Qt 与 MCP 共用设置文件、版本和结果失效规则。 |
| `analyze` | 分析当前范围，复用有效结果。区分尚未分析、结果已过期、分析后没有符合条件的词。 |
| `list_terms` | 按关键词和分页查询词语、出现次数、覆盖篇数及生效归属。保留界面的搜索条件、排序和选中项。 |
| `search_documents` | 在当前范围按正文子串或分词命中关系查找原文。返回匹配总数和一页结果，每项含文档标识、原文片段，以及可为空的标题、日期和时刻。 |
| `read_document` | 按当前阅读或搜索结果的文档标识、字符偏移和长度分段返回正文。 |
| `get_word_lists` | 分页查看个人词典或停用词，或按指定词语查询生效归属。未导入、未分析时也可读取。 |
| `set_word_membership` | 为一批词指定目标归属，支持预查变更。确认提交后返回新增、移出、未变化的词和分析是否过期。 |
| `set_layout` | 一次设置一个选项，沿用界面偏好。字体从桌面端列出的选项中选择。单独改配色保留位置和字号。 |
| `preview_mask` | 按文字配方或图片路径返回轮廓缩略图、实际尺寸及适用的字号。保留当前排版、成图和编辑草稿。 |
| `set_mask` | 明确指定 `text`、`image` 或 `none`，应用文字、图片或清除蒙版。 |
| `generate_cloud` | 根据词频与当前排版生成词云，已有有效成图时复用。返回尺寸、实际排入词数及版本，可按需返回成图缩略图。 |
| `export_png` | 指定包含文件名的绝对路径和预期版本，新建 PNG 并返回保存位置。 |
| `cancel_task` | 使用当前工作台标识和任务号，仅取消匹配且可取消的前台任务。 |

### 读取当前选中项

用户问「这篇写了什么」「把我勾选的词加入停用词」时，先重新调用 `get_state`。可选的 `focus` 来自 Qt 正在展示的原文或词频选择。读取与业务快照在同一次窗口线程调度中完成。切换选中项保持 `version` 不变，MCP 每次直接查询界面。

| 当前界面 | 返回的 `focus` |
| --- | --- |
| 展开全文，包括自动展开的单篇无日期文章 | `document_id`，可交给 `read_document` |
| 词频详情、命中列表 | `words`，包含高亮行或实际回查词 |
| 从命中列表打开全文 | 同时返回 `document_id` 和 `words` |
| 多选 | 按勾选顺序返回完整的 `words`。超过 8 个词或容量上限时只返回 `word_count` |

默认查询沿用原来的正文和路径规则。`focus` 在紧凑 UTF-8 JSON 中最多增加 128 字节。原文列表、文件页、多选空集、设置、导入清单、弹窗和年度关键词阅读均省略 `focus`。年度关键词的命中范围由回顾年份决定，原文查询沿用工作台分析范围。

### 查询原文

启用连接后，Agent 可直接读取当前范围内已导入的正文。文件清单按需调用 `list_files` 获取，路径来自当前原文的 `DocumentOrigin.path`。`get_state` 保持精简，只有主动查询才返回片段或正文。

按日期筛选前读取 `get_state` 的 `dated_count`。尚未导入原文时，`set_scope` 返回 `no_source`。已导入且全部无日期时，日期筛选返回 `empty_scope`，原范围保持不变，仍可按 `all` 或 `undated` 分析。手动设定起止日期时，已有带日期原文的工作区允许选择空区间，此时 `scope_count` 为 0，`analyze` 返回 `empty_scope`。

[原文查询](../src/wordkeep/application/sources/documents.py)通过 `WorkbenchAPI.documents()` 读取当前分析范围的有序原文。窗口与 MCP 按同一组分词命中标识筛选文档并截取片段。每篇原文在导入时分配独立的内部标识，追加与筛选时保持稳定，移除后重新导入会获得新标识。记录的外部标识和文件行号保留在导入来源中。检索在后台执行，返回前重新核对版本。分页位置由调用方传入，界面保留当前的选中词和阅读位置。

### 让 Agent 理解词表

工具说明和查询结果使用同一套[归属规则](../src/wordkeep/domain/wordlists/snapshot.py)和[分词规则](../src/wordkeep/engines/analysis/__init__.py)。即使只安装 MCP，Agent 也能从工具说明了解下面的区别。

| 概念 | 对分析的影响 |
| --- | --- |
| 个人词典 `dictionary` | 帮助识别专名或短语。命中的整词跳过词长和最低出现次数限制。 |
| 停用词 `stopwords` | 参与整词识别，统计时按整词排除。 |
| 普通词 `normal` | 从两张表中移出，恢复默认分词和筛选规则。 |

词频是当前素材和范围的统计结果。两张词表保存在用户配置目录，对以后导入的素材也生效。每个词只有一个生效归属。工具可以查询未进入词频结果的词，例如已被排除的停用词。

例如「把拾言当成一个词，忽略今天」。先查两词的归属，说明将长期影响后续分析。用户只要求建议时返回预查结果。明确要求修改时按目标归属分别提交，复用[双表冲突检查](../src/wordkeep/application/settings/store.py)。每批操作一次写入两张表，重复设置相同归属没有副作用。有效词条变化后，工作台清除过期分析和成图。后续需要结果时再单独发起分析。整表草稿和整表覆盖保留在设置页。

### 蒙版与预览

文字配方包含文字、字体、宽高、自动或指定字号、粗体和斜体，图片使用本机绝对路径。复用[蒙版渲染和读取](../src/wordkeep/application/cloud/masks.py)。预览由显式请求触发。应用时传回完整参数，可携带预览内容摘要校验文件或字形是否改变。无需维护 Agent 专属草稿或预览编号。

生成和换色期间，窗口禁用蒙版操作，`set_mask` 返回 `busy`。改变蒙版后，保留当前词频并使旧图失效。界面显示已应用的蒙版，`generate_cloud` 按真实词频生成。文字蒙版恢复已保存的配方，图片蒙版只在当前工作台生效。轮廓预览和真实成图的缩略图分别标记为 `mask` 和 `cloud`。

## 人和 Agent 如何交接

以「用 2026 年 3 月的记录做一张拾言形状的词云，等我看过再保存」为例。

1. 读取当前状态，直接指定年份和月份。界面同步选中三月，重复调用仍保持三月。
2. 分析后按需查词频。若用户调整词表，重新读取状态，按需重新分析。预览并应用文字蒙版，生成词云。
3. 用户手动换色后说「导出现在这张」，Agent 重新读取当前版本并导出。若用户指定先前确认的版本，发现版本已变化则停下说明情况。

### 版本与任务约定

工作台已有两种标识，分别回答「操作的内容还是刚才那一版吗」和「操作的任务还是刚才那一次吗」。它们只用于调用时校验，用户无需记录，也无需在 MCP 另存历史。

| 标识 | 已有实现 | Agent 使用场景 |
| --- | --- | --- |
| 工作台修订号 `Revision` | 包含工作台实例标识、素材版本、当前分析范围、分析版本、排版版本和成图版本。[生成和导出](../src/wordkeep/application/workbench/api.py)已使用它核对结果。 | 用户预览后换色，要求导出之前确认的图片时，旧修订号会阻止误存新图。要求导出当前图片时，重新读取最新修订号。 |
| 任务号 `task_id` | [TaskRunner](../src/wordkeep/application/tasks/runner.py)以工作台实例标识和递增序号组成任务号，运行、等待确认和取消期间沿用同一任务号。 | 第 7 次任务已结束，第 8 次正在生成，延迟到达的「取消 7」只能返回任务不匹配，当前任务继续执行。 |

工作台重开时创建新的实例标识。调用方原样传回 `task_id`，旧窗口的任务号在新窗口失效。

- **版本校验。** [Snapshot.version](../src/wordkeep/application/workbench/queries.py) 由 `Revision`、回顾年份和图表选择派生。接入层将 `expected_version` 与当前快照的版本摘要比对，取消任务单独核对任务标识。桌面端在同一次调度中校验版本、检查可用性并提交命令。版本不符返回 `revision_changed`。任务进度、搜索和滚动位置不影响版本。
- **任务交接。** 耗时命令订阅 `Operation.changed`，异步等待完成并转发进度。运行期间允许查询状态和取消，冲突的操作返回 `busy`。MCP 提交导入、替换和移除时只为本次命令传 `confirmed=True`。若窗口已有手动确认，冲突的命令返回 `blocked` 和 `import_review` 或 `confirm_replace`，保留原任务及勾选项。
- **取消任务。** 复用[主窗口「取消」和 Esc](../src/wordkeep/qt/qml/Main.qml)对应的 [TaskRunner.cancel](../src/wordkeep/application/tasks/runner.py)。读取原文时的导入与追加、当前范围分词、年度关键词分析和词云生成都响应任务停止信号。[词云调度器](../src/wordkeep/application/cloud/runner.py)收到信号后终止本次生成进程，保留上次有效成图。收到取消请求后先进入 `cancelling`，任务结束才报告 `cancelled`。手动导入清单由窗口确认或取消。
- **连接中断。** [取消 MCP 请求](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)或断线停止本次等待，已提交的工作台任务由用户或 `cancel_task` 控制。重连后先读状态。
- **返回结果。** 按 [MCP 工具约定](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)提供结构化结果和简短说明。受阻或失败时标记 `isError`，附原因码。等待选择、分析结果为空各自保留业务含义。

## 工作台接口与验收

Qt 和 Python 共用同一份 [WorkbenchAPI](../src/wordkeep/application/workbench/api.py)。这一阶段的验收覆盖[工作台命令](../tests/application/workbench/)、[窗口状态](../tests/qt/test_window.py)和[命令与界面交替操作](../tests/qt/test_analysis.py)。

| 工作项 | 已提供的接口 | 验收场景 |
| --- | --- | --- |
| 统一操作条件和查询 | `WorkbenchAPI.edit_dates` 管理当前来源的日期草稿，`Snapshot.date_draft` 参与 `Snapshot.unavailable` 判断。快照列出可选年份、当前选择、词表计数、蒙版配方、成图尺寸和实际排入词数。`terms` 同时返回生效归属。 | 未填完日期时，分析、生成和导出均受限。读取快照、查询词语保留输入和选中项。 |
| 明确分析范围 | `set_period("month", "3", year=2026)` 一次校验年份、时段和范围内的记录。 | 从 2025 年切换至 2026 年 3 月只触发一次变化。重复提交保持三月，非法月份或空时段保留原范围。 |
| 补齐词表命令 | `word_list` 分页列词，`memberships` 查归属，`preview_word_membership` 预查变更。全局 `update_word_list` 与词频行 `set_word_membership` 共用双表保存。 | 导入前加专名，分析后移入停用词、恢复普通词。冲突时保留外部修改，重复操作保留有效结果。 |
| 补齐蒙版命令 | `preview_mask` 接受文字配方或图片路径，返回原尺寸轮廓和适用的字号。`set_mask` 接受相同输入、已确认的蒙版或 `None`。 | 预览保留弹窗草稿，应用后界面同步。切换和清除蒙版保留词频。 |
| 统一版本和任务检查 | 跨入口命令传 `expected=snapshot.version`，任务确认和取消传 `task_id`。 | 手动换色后拒绝按旧版本导出。重开窗口拒绝旧任务号。按钮和 Esc 都能取消 Python 发起的生成。 |

## 接入测试

[客户端测试](../tests/agent/test_mcp.py)通过本机 HTTP 调用全部 19 个工具，覆盖本机直连、目标与来源校验、绝对路径、文件清单和整份移除、进度、断线、取消、原文查询与移除、分析设置、空结果、错误详情、词表、两类蒙版及导出。[窗口集成测试](../tests/qt/test_agent.py)验证端口占用时继续导入、换端口后直连、重开窗口和手动关闭后的连接状态，以及两端交替追加、筛选、按标识查看命中、移除，以及手动确认与 MCP 请求的隔离。[Qt 端到端测试](../tests/e2e/test_agent.py)从 MCP 批量导入后连续完成真实模型分析与成图，手动换色后校验导出内容，重开窗口核对版本变更。

## 技能与插件

首页和「设置 → Agent 连接」共用安装包导出和指令复制操作。[技能](../src/wordkeep/agent/plugins/skills/wordkeep/SKILL.md)介绍素材整理、词表、蒙版及典型操作顺序。[插件](../src/wordkeep/agent/plugins/)按宿主格式打包技能与当前 MCP 地址。

年度回顾和分享卡保留在桌面端。

## 无状态能力的边界

**首版提供工作台操作。** 每次 MCP 请求都从当前工作台读取最新状态。查询当前词频虽是只读操作，仍然依赖当前工作台。

真正适合无状态调用的是输入完整、一次返回结果的任务，例如校验一份 JSONL，或根据明确给出的词频、字体和尺寸生成 PNG。只有出现批量制图、定时执行等需要独立于工作台运行的需求，再按需开放这些工具。届时复用现有计算逻辑，显式传入所需参数，保持当前工作台不变。
