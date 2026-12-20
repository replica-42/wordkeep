# 拾言的 Agent 接入与工作台同步

[连接方法与工具参数](usage/MCP.md) · [分层与分包规范](architecture.md)

## 共用工作台

**人和 Agent 操作同一个工作台。** Agent 选中三月并分析，用户能在 Qt 界面看到三月的原文、分词进度和词频。用户手动换色后，让 Agent「导出这一版」，导出的就是界面上这张图。

每个窗口的[工作台](../src/wordkeep/application/workbench/__init__.py)统一管理素材、分析范围、词表快照、分析结果、排版、成图和任务状态。QML 绑定这些状态，MCP 查询同一份状态并提交操作。

分析缓存、模型和任务队列都由桌面端管理。Agent 断开后，用户可在原处继续操作。

## 交互约定

- **按目标操作。** Agent 连续两次要求「分析范围设为三月」，范围仍是三月。界面保留再次点击三月回到全年的手势。
- **用户可以随时接手。** 分析、生成和取消沿用工作台流程。Agent 按用户意图确认自己发起的导入、替换和移除。窗口已有的手动确认由用户处理。读取词频等查询保留用户的选中项和阅读位置。
- **以当前界面为准。** 用户在 Agent 预览后又换了素材或排版，针对旧预览的导出返回 `revision_changed`。

## 传输选型与生命周期

[本机服务](../src/wordkeep/agent/connection/service.py)在拾言进程内运行。每个请求都从当前窗口读取状态，连接本身只负责传输。

```text
Agent 宿主 ── HTTP /mcp ── wordkeep.agent ── Qt 线程投递 ──┐
                                                        ├── WorkbenchAPI ── Workspace / TaskRunner
                                      QML ↔ ViewModel ──┘
```

### 连接与文件访问

- 服务默认启用，采用 [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)，只监听 `127.0.0.1`，默认端口为 `17942`。本机客户端直接访问 `/mcp`，无需令牌。启用服务后，本机程序可读取原文、调整设置与词表、修改工作区及导出图片。服务校验 `Host`，请求带有 `Origin` 时校验来源与监听地址一致。
- 「设置 → Agent 连接」即时保存开关和端口。首次启动使用默认值，旧版 `agent.json` 自动保留开关并更新为 `enabled` 和 `port` 两项。切换端口只重启本窗口的服务，复制配置、安装指令和导出插件共用已保存的地址。
- 后台线程绑定端口。端口已占用时，工作台照常打开，状态栏提供「更换端口」入口。Windows 多开时各窗口拥有独立工作台，已监听的窗口继续使用原端口。
- 随[工作台窗口](../src/wordkeep/qt/shell/desktop.py)启停。最小化时继续服务。退出确认期间限制写操作，取消退出时恢复。确认关闭后停止接收请求，解除绑定，再释放工作台。macOS 从 Dock 重开会创建新工作台，必须重新读取状态。新窗口会拒绝携带旧版本的写入请求。
- Agent 使用本机绝对路径指定原文、蒙版和导出位置，应用按当前用户的文件权限执行。导出只创建新文件，同名时返回冲突。导入默认追加，普通文章按来源和正文去重，记录按实际路径与行号跳过已有行。用户明确要求替换全部时传 `mode="replace"`。

### 模块职责

| 位置 | 职责 |
| --- | --- |
| [wordkeep.agent](../src/wordkeep/agent/__init__.py) | 定义工具、协议转换、HTTP 服务和请求来源校验。按工具清单调用工作台公开能力。协议处理与 Qt 事件循环分开执行。 |
| [qt.viewmodels](../src/wordkeep/qt/viewmodels/agent.py)、`qt.adapters` | 随窗口启停服务，绑定现有 [WorkbenchAPI](../src/wordkeep/application/workbench/api.py) 和 [Dispatcher.post](../src/wordkeep/qt/adapters/dispatch.py)。工作台快照读取、版本校验和命令提交均在窗口线程完成。 |
| `application` | 给 Qt 和 Agent 提供同一套操作条件、查询和业务命令。通过[任务快照和命令结果](../src/wordkeep/application/tasks/operations.py)读取进度和执行结果，由 `api.changed` 驱动界面刷新。 |

沿用[分层规范](architecture.md)。MCP SDK 和 HTTP 依赖限定在接入层。前台任务交给工作台的任务执行器。原文检索、蒙版试排和返回给客户端的缩略图在窗口线程外计算。

## 工具与工作台命令

[工具注册表](../src/wordkeep/agent/tools/arguments.py)中的参数模型同时用于客户端发现和运行时校验。[调用指南](usage/MCP.md#工具调用约定)列出各工具的参数与返回值。年度回顾、分享卡和按字导出 ZIP 由桌面界面提供。

[命令适配](../src/wordkeep/agent/tools/commands.py)负责将客户端参数转换为工作台调用。以下几处需要区分两层接口。

| MCP 工具 | 工作台调用及约束 |
| --- | --- |
| `import_files` | 按 `mode` 显式传入 `append`。工具默认追加，Python 接口默认替换。导入时通过 `on_batch` 收集本批的跳过和失败信息。 |
| `remove_article`、`remove_file` | 分别调用 `remove_document` 和 `remove_file`。前者接收当前范围的原文标识，后者按绝对路径移除整份来源。 |
| `set_word_membership` | 默认用 `preview_word_membership` 预查。`apply=true` 时调用全局 `update_word_list`，允许在导入前改词。工作台同名的 `set_word_membership` 供有效词频表使用。 |
| `export_png` | 使用 `overwrite=False`，文件已存在时返回 `file_exists`，保留原文件。 |

### 读取当前选中项

用户问「这篇写了什么」「把我勾选的词加入停用词」时，先重新调用 `get_state`。可选的 `focus` 来自 Qt 正在展示的原文或词频选择。读取与业务快照在同一次窗口线程调度中完成。切换选中项保持 `version` 不变，MCP 每次直接查询界面。

| 当前界面 | 返回的 `focus` |
| --- | --- |
| 展开全文，包括自动展开的单篇无日期文章 | `document_id`，可交给 `read_document` |
| 词频详情、命中列表 | `words`，包含高亮行或实际回查词 |
| 从命中列表打开全文 | 同时返回 `document_id` 和 `words` |
| 多选 | 按勾选顺序返回完整的 `words`。超过 8 个词或容量上限时只返回 `word_count` |

[选中项编码](../src/wordkeep/agent/tools/state.py)将 `focus` 的增量控制在 128 字节以内，按紧凑 UTF-8 JSON 计算。原文列表、文件页、多选空集、设置、导入清单、弹窗和年度关键词阅读均省略 `focus`。年度关键词的命中范围由回顾年份决定，原文查询沿用工作台分析范围。

### 查询原文

启用连接后，Agent 可直接读取当前范围内已导入的正文。文件清单按需调用 `list_files` 获取，路径来自当前原文的 `DocumentOrigin.path`。`get_state` 保持精简，只有主动查询才返回片段或正文。

按日期筛选前读取 `get_state` 的 `dated_count`。尚未导入原文时，`set_scope` 返回 `no_source`。已导入且全部无日期时，日期筛选返回 `empty_scope`，原范围保持不变，仍可按 `all` 或 `undated` 分析。手动设定起止日期时，已有带日期原文的工作区允许选择空区间，此时 `scope_count` 为 0，`analyze` 返回 `empty_scope`。

[原文查询](../src/wordkeep/application/sources/documents.py)通过 `WorkbenchAPI.documents()` 读取当前分析范围的有序原文。按词频命中回查时，窗口与 MCP 使用同一组分词命中标识。按字面搜索时，MCP 的 `query` 只匹配正文，窗口还可查标题、日期和来源。每篇原文在导入时分配独立的内部标识，追加与筛选时保持稳定，移除后重新导入会获得新标识。记录的外部标识和文件行号保留在导入来源中。检索在后台执行，返回前重新核对版本。分页位置由调用方传入，界面保留当前的选中词和阅读位置。

### 让 Agent 理解词表

工具说明、技能和查询结果遵循同一套[归属规则](../src/wordkeep/domain/wordlists/snapshot.py)和[分词规则](../src/wordkeep/engines/analysis/__init__.py)。

| 概念 | 对分析的影响 |
| --- | --- |
| 个人词典 `dictionary` | 帮助识别专名或短语。命中的整词跳过词长和最低出现次数限制。 |
| 停用词 `stopwords` | 参与整词识别，统计时按整词排除。 |
| 普通词 `normal` | 从两张表中移出，恢复默认分词和筛选规则。 |

词频是当前素材和范围的统计结果。两张词表保存在用户配置目录，对以后导入的素材也生效。每个词只有一个生效归属。工具可以查询未进入词频结果的词，例如已被排除的停用词。

例如「把拾言当成一个词，忽略今天」。先查两词的归属，说明将长期影响后续分析。用户只要求建议时返回预查结果。明确要求修改时按目标归属分别提交，复用[双表冲突检查](../src/wordkeep/application/settings/store.py)。每批操作一次写入两张表，重复设置相同归属没有副作用。有效词条变化后，工作台清除过期分析和成图。后续需要结果时再单独发起分析。整表草稿和整表覆盖保留在设置页。

### 蒙版与预览

- `preview_mask` 在窗口线程获取画布和字体选项，在后台调用 [WorkbenchAPI.preview_mask](../src/wordkeep/application/workbench/api.py) 试排文字或读取图片。响应包含轮廓缩略图、实际尺寸、配方和轮廓摘要 `digest`。窗口中的编辑草稿、排版和成图保持原样。
- `set_mask` 重新接收完整配方或图片路径。提供 `digest` 时先核对轮廓，内容有变化返回 `mask_changed`。提交时再检查工作台版本和操作条件。蒙版变化后保留当前词频，清除旧图。已应用的文字配方可跨会话恢复，图片蒙版只在当前窗口生效。
- 窗口的「配色示例」使用内置样例词。`generate_cloud` 使用工作台实际词频。工具返回的轮廓和正式成图分别标记为 `image_kind="mask"` 和 `image_kind="cloud"`。

## 人和 Agent 如何交接

以「用 2026 年 3 月的记录做一张拾言形状的词云，等我看过再保存」为例。

1. 读取当前状态，直接指定年份和月份。界面同步选中三月，重复调用仍保持三月。
2. 分析后按需查词频。若用户调整词表，重新读取状态，按需重新分析。预览并应用文字蒙版，生成词云。
3. 用户手动换色后说「导出现在这张」，Agent 重新读取当前版本并导出。若用户指定先前确认的版本，发现版本已变化则停下说明情况。

### 版本与任务约定

- **版本校验**。[工作台快照](../src/wordkeep/application/workbench/queries.py)的 `version` 包含 `Revision`、回顾年份和图表选择。`Revision` 包含工作台实例、来源、范围、分析、排版与成图修订信息。MCP 返回这个版本的摘要。提交命令时在同一次窗口线程调度中核对 `expected_version` 并检查操作条件。版本不符返回 `revision_changed`。读取进度、选词和滚动保留版本。
- **任务跟踪**。[TaskRunner](../src/wordkeep/application/tasks/runner.py)用工作台实例标识和递增序号组成任务号，重开窗口后旧任务号失效。[Bridge](../src/wordkeep/agent/tools/bridge.py)订阅 `Operation.changed` 和 `api.changed`，只转发当前请求对应的进度，任务结束、等待确认或请求中断时解除订阅。
- **确认**。MCP 只为本次导入、替换或移除传 `confirmed=True`。窗口已有手动确认时，冲突的命令返回 `blocked` 和相应原因，例如 `import_review` 或 `confirm_replace`。窗口保留原任务及勾选项。
- **取消**。`cancel_task` 核对当前 `task.id` 和可取消状态，复用[窗口「取消」和 Esc](../src/wordkeep/qt/qml/Main.qml)的处理流程。工作台先进入 `cancelling`，任务结束后报告 `cancelled`。[词云调度器](../src/wordkeep/application/cloud/runner.py)终止本次生成进程，保留上次有效成图。断线或[取消 MCP 请求](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)结束客户端等待。已提交的任务仍由工作台管理，重连后可查进度或按任务号取消。
- **返回结果**。[协议层](../src/wordkeep/agent/tools/protocol.py)在 `structuredContent` 和 JSON 文本中返回相同内容，缩略图单独附为 PNG。`blocked`、`failed` 和被取消的原任务标记 `isError=true`。`cancel_task` 本身成功取消任务时返回 `cancelled`，按成功处理。

## 接入测试

[客户端测试](../tests/agent/test_mcp.py)通过本机 HTTP 调用全部 19 个工具，覆盖本机直连、目标与来源校验、绝对路径、文件清单和整份移除、进度、断线、取消、原文查询与移除、分析设置、空结果、错误详情、词表、两类蒙版及导出。[窗口集成测试](../tests/qt/test_agent.py)验证端口占用时继续导入、换端口后直连、重开窗口和手动关闭后的连接状态，以及两端交替追加、筛选、按标识查看命中、移除，以及手动确认与 MCP 请求的隔离。[Qt 端到端测试](../tests/e2e/test_agent.py)从 MCP 批量导入后连续完成真实模型分析与成图，手动换色后校验导出内容，重开窗口核对版本变更。

## 技能与插件

首页和「设置 → Agent 连接」共用安装包导出和指令复制操作。[技能](../src/wordkeep/agent/plugins/skills/wordkeep/SKILL.md)介绍素材整理、词表、蒙版及典型操作顺序。[插件](../src/wordkeep/agent/plugins/)按宿主格式打包技能与当前 MCP 地址。

安装包生成步骤见[开发指南](development.md#agent-插件与技能)，真实客户端试用素材和核对表见[江边手记](../agent-eval/README.md)。
