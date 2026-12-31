# 让本机 Agent 操作拾言

Agent 和你共用当前窗口。你可以让它分析文章、试做文字蒙版，自己在窗口里换色，再让它导出你选好的那一版。

## 安装插件或技能

在首页点击 **导出安装包**，按下表选择适合客户端的插件或技能 ZIP。也可以点 **复制安装指令**，把指令交给能读取本机文件的助手。导入内容后，点 **＋ 追加** 旁的 **Agent 连接** 也能找到这两个操作。关闭连接后仍可导出或复制，开关保持关闭。已有拾言 MCP 连接的用户只需安装通用技能，原有连接继续使用。

| 客户端 | 选择的安装包 | 安装方式 |
| --- | --- | --- |
| [Codex](https://developers.openai.com/plugins/build/plugins) | Agent Plugins | 将 ZIP 解压到 `wordkeep` 目录，按本地插件市场的方式添加该目录并安装 |
| [Antigravity](https://antigravity.google/docs/plugins/) | Agent Plugins | 将 ZIP 解压到用户插件目录 `~/.gemini/config/plugins/wordkeep/` |
| [Claude Code](https://code.claude.com/docs/en/plugins/install) | Claude 插件 | 解压到独立目录，加入本地插件市场。临时试用可[直接加载 ZIP](https://code.claude.com/docs/en/cli-reference) `claude --plugin-dir ./wordkeep-claude-<版本>.zip` |
| [Qoder](https://docs.qoder.com/zh/qoder/plugins) | Claude 插件 | 在「扩展 → 插件 → 添加插件 → 导入插件」中选择 ZIP |
| [千问办公](https://help.aliyun.com/zh/qwenwork/expert-kit) | Claude 插件 | 在「专家套件 → 添加 → 上传套件」中选择 ZIP |
| [WorkBuddy](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market) | 通用技能 | 在「添加技能 → 上传技能」中选择技能包，另行添加自定义连接器 |
| [DeepSeek Harness（DSH）](https://deepseek-harness.github.io/deepseek-harness/reference/subsystems/skills) | 通用技能 | 将 ZIP 中的 `wordkeep` 文件夹放入用户技能目录，或项目的 `.dsh/skills/`，另行添加 MCP 连接 |

插件包含[拾言技能](../../src/wordkeep/agent/plugins/skills/wordkeep/SKILL.md)和本机服务地址。独立技能也能指导助手整理词云素材。要直接操作当前窗口，请按下面的步骤配置连接。

## 首次连接

1. 打开拾言。MCP 默认随窗口启动，最小化时继续运行，关闭窗口时停止。本机程序可通过这个连接读取原文并操作当前工作台。可在 **设置 → Agent 连接** 中关闭服务，拾言会记住你的选择。
2. 插件已列出 `wordkeep` 服务时，可以直接使用。若只安装了通用技能，在 **设置 → Agent 连接** 中点 **复制 MCP 配置**，将 `wordkeep` 这一项添加到客户端。
3. 返回工作台，告诉助手「调用拾言的 get_state，告诉我当前有多少篇原文」，核对篇数和范围。

默认地址为 `http://127.0.0.1:17942/mcp`，使用 Streamable HTTP，本机直连无需令牌。手动添加连接时可参考以下配置。

```json
{
  "mcpServers": {
    "wordkeep": {
      "type": "http",
      "url": "http://127.0.0.1:17942/mcp"
    }
  }
}
```

## 更换端口

端口被占用时，拾言照常打开，你可以继续导入和分析。点击工作台底部的 **更换端口**，或打开 **设置 → Agent 连接**，输入新端口并点 **应用端口**。如果原端口已释放，点 **重试连接** 即可。

Windows 同时打开多个窗口时，每个窗口都有独立的工作区。可为新窗口选择空闲端口，助手会操作连接地址对应的窗口。下次启动默认使用最近保存的端口。

拾言会记住新端口。已配置的客户端需要更新地址，可以重新复制配置、复制安装指令交给助手，或重新导出并安装插件。

## 文件由 Agent 指定

连接后，Agent 可以读取当前范围内的原文、调整分析设置和全局词表、生成词云。导入原文、读取蒙版图片和保存词云时，Agent 直接传入本机绝对路径，拾言以当前用户的文件权限读写。请在 Agent 端指定要使用的文件和保存位置。

## 可以直接交给 Agent 的请求

> 先看当前窗口打开了什么。导入我选好的《游记.docx》，分析后列出出现最多的 20 个词。先给我看建议排除的词，等我确认后再改词表。

> 把「日记.jsonl」和「随笔.md」一起追加到当前窗口。告诉我追加了多少篇、跳过了哪些文件。先统计全部内容，再单独列出无日期原文里的高频词。

> 从工作区移除整份「日记.jsonl」，保留其他文件。先告诉我会移除多少篇，等我在对话里同意后再移除。

> 找出提到「书店」的记录，按日期列出原文片段。再读一下最近那条记录的全文，告诉我当时在读什么。

> 看我现在打开的这篇文章，帮我概括一下师傅为什么把钟拨慢。

> 我勾选的几个词分别出现了多少次，覆盖多少篇？请预览把它们加入停用词后的变化，先别保存。

> 选中 2026 年 3 月的记录，分析后用加粗的「拾言」做文字蒙版。先给我看轮廓，再用实际词频生成一张词云给我看。

> 我手动换好了配色，请把当前这版导出到桌面，文件名用「三月.png」。如果重名，保留原文件并换个名字。

通过助手导入、替换或移除原文时，助手按你的要求确认操作，拾言直接更新窗口。如果想先看影响，可以告诉助手「等我同意再执行」。自己在窗口里操作时，仍可勾选文件、确认替换或取消移除。

词表修改会保存在本机，对以后导入的内容也生效。个人词典帮助识别专名，命中的整词跳过词长和最低次数限制。停用词按整词排除。恢复为普通词会将它从两张表中移出。

## 工具调用约定

下表列出客户端可调用的工具。年度回顾、分享卡和文字蒙版按字导出 ZIP 可在桌面窗口操作。

先调用 `get_state`。表中标有「版本」的操作都要把上次结果中的 `version` 原样传给 `expected_version`。连续操作时使用每一步返回的新版本。取消任务单独使用 `task.id`。

| 工具 | 校验 | 参数和结果 |
| --- | --- | --- |
| `get_state` | 查询 | 当前素材、范围、分析设置、分析结果、工作台错误、词表摘要、排版、成图、任务和受限原因。有当前原文或词语时附上 `focus`。传 `options=true` 还会列出字体和调色盘名称。 |
| `import_files` | 版本 | `paths` 为本机绝对路径数组。可混选 JSONL、NDJSON、TXT、MD、DOC、DOCX、ZIP 和文件夹。文件夹与 ZIP 递归读取普通文章。默认 `mode="append"` 追加全部有效项并保留范围。仅在明确要求替换全部时传 `mode="replace"`。 |
| `list_files` | 查询 | 列出工作区全部来源，按文件名和路径排序。每项含文件名 `name`、绝对路径 `path` 和剩余篇数 `document_count`。返回文件总数 `total` 和下一页起点 `next_offset`，可传 `expected_version` 核对版本。 |
| `remove_file` | 版本 | 传 `list_files` 返回的 `path`。直接移除这个文件的所有原文，包括筛选范围外的内容。ZIP 整包移除，文件夹内的普通文档按文件移除。磁盘原件保留。 |
| `remove_article` | 版本 | 传 `search_documents` 返回的 `document_id`，从工作区移除当前范围内的一篇文章或一条记录。移除最后一篇后工作区清空，保留原文件。 |
| `set_scope` | 版本 | `kind="all"` 选全部内容，`kind="undated"` 只选无日期原文，`kind="year"` 配合 `year` 选全年。`month` 和 `hour` 同时传年份和对应数值。`day` 传日期，`range` 传含首尾的 `start`、`end`。日期格式为 YYYY-MM-DD。 |
| `set_analysis_settings` | 版本 | 传正整数 `min_occurrences` 保存最少出现次数。设置对后续导入也生效。修改后自动汇总已分析的范围。 |
| `analyze` | 版本 | 仅对当前范围中缺少统计的原文分词，返回整个范围的结果。`analysis="empty"` 表示已分析，符合筛选条件的词数为零。`empty_hint` 给出当前次数要求和短文本提示。 |
| `list_terms` | 查询 | `query` 过滤词语，`sort_by` 可选 `occurrences`、`document_count`、`word`。默认按出现次数降序，`ascending=true` 改为升序。返回出现次数、覆盖篇数和词表归属。 |
| `search_documents` | 查询 | `query` 在正文中查找字面子串，忽略大小写。也可以传 `term` 查询词频表中某个词实际命中的文档。省略条件时浏览当前范围。`offset` 按篇计，`limit` 默认 20，范围 1–100。 |
| `read_document` | 查询 | 传 `get_state.focus` 或搜索结果中的 `document_id` 读取导入时的正文。`offset` 从 0 开始，`length` 默认 4000 个字符，范围 1–20000。 |
| `get_word_lists` | 查询 | 用 `kind="dictionary"` 或 `"stopwords"` 分页读取一张全局词表，或传 `words` 数组查指定词的归属。导入前也可用。 |
| `set_word_membership` | 版本 | `words` 数组和 `target` 指定归属，可选 `dictionary`、`stopwords`、`normal`。默认预查，明确同意后传 `apply=true` 保存。生效词条变化后重新分析。 |
| `set_layout` | 版本 | 每次传一个 `key` 和 `value`。`width`、`height` 为 1–65535 的整数，应用蒙版时由蒙版决定。`max_words` 为 1–10000 的整数，`scale` 为 1–4，可用小数。`font`、`colormap` 使用 `get_state(options=true)` 返回的名称。单独换色保留排版。 |
| `preview_mask` | 查询 | `kind="text"` 传 `text`，可选 `font`、`width`、`height`、`font_size`、`bold`、`italic`。省略字号自动适配。`kind="image"` 将图片的本机绝对路径传给 `path`。返回轮廓缩略图、尺寸和 `digest`。 |
| `set_mask` | 版本 | 使用与预览相同的参数，可附 `digest` 校验轮廓。传 `kind="none"` 清除蒙版。变更后生成词云即可。 |
| `generate_cloud` | 版本 | 根据当前词频生成或复用成图，返回尺寸和排入词数。`thumbnail=true` 附 PNG 缩略图，`force=true` 重新排版。 |
| `export_png` | 版本 | `filename` 传含文件名的本机绝对路径，自动补齐 .png 后缀，重名返回 `file_exists`。 |
| `cancel_task` | 任务号 | 读取 `task.cancellable` 后，把该任务的 `task.id` 传给 `task_id`。任务停止后返回 `cancelled`。 |

文件、词频和词表分页的 `offset` 从 0 开始，`limit` 默认 50，范围 1–500。工具会同时返回结构化内容和 JSON 文本。蒙版和成图缩略图的长边最多 640 像素。

## 一起分析日记和文章

记录文件按篇读取日期，允许省略日期字段。普通文章优先使用 Markdown 文档头的 `date`，其次取文件名开头的 `YYYY-MM-DD`。参阅[导入示例](Usage.md#1-导入内容并分析词频)。一份 JSONL 内也能同时包含有日期和无日期的原文，此时 `source="records"`，日期覆盖情况由 `dated_count` 和 `undated_count` 给出。

1. 调用 `get_state`，用返回的版本调用 `import_files(paths=["/Users/mei/日记.jsonl", "/Users/mei/随笔.md"], expected_version=…)`。下一步使用导入结果中的 `version`。
2. `source="mixed"` 表示同时有记录和普通文章。`total_count`、`dated_count`、`undated_count` 分别是总篇数、有日期篇数、无日期篇数。`scope_count` 是当前范围篇数，`missing_count` 是其中待分词的篇数。`imported_count` 是本次导入篇数，追加时 `outside_scope_count` 表示其中落在当前范围外的篇数。
3. 一起统计时调用 `set_scope(kind="all", expected_version=…)`，只分析无日期原文可用 `kind="undated"`。切换后查看 `analysis`。已有完整统计时，工作台自动汇总。`ready` 可直接调用 `list_terms`，`empty` 查看 `empty_hint`。需要补齐原文时，用新版本调用 `analyze`。
4. 判断当前范围时以 `scope` 为准，取值为 `all`、`undated` 或 `range`，空工作区为 `null`。当 `scope="range"` 时，`period` 给出日期和可选小时。即使日期跨度覆盖所有年份，范围也只包含有日期的原文。

同批有文件读取失败时，仍会导入其他有效文件。`skipped_files` 列出重复项，`failed_files` 列出失败项，两者都包含名称、位置和原因。`scan_skipped` 按原因汇总文件夹和 ZIP 扫描时跳过的项目。追加时整批重复会返回成功，新增 0 篇。整批读取失败会返回 `operation_failed`。这两种情况都保留已有原文和分析结果。

## 从工作区移除一个文件

调用 `list_files`，按文件名和路径核对来源。同一份 JSONL 含有 212 篇原文时，文件清单会返回一项，`document_count` 为 212。即使当前日期范围只选中了 148 篇，整份移除仍会影响这 212 篇。

将这一项的 `path` 和清单的 `version` 分别传给 `remove_file` 的 `path` 和 `expected_version`。调用成功后可用 `list_files` 核对剩余文件。只需移除其中一篇时，用 `search_documents` 查询标识，再调用 `remove_article`。

## 从词频回到原文

用户说「这篇」时，重新调用 `get_state`，用 `focus.document_id` 读取当前全文。用户说「选中的词」时，读取 `focus.words`。单选取当前高亮词，包括自动高亮的首词。多选按勾选顺序返回。超过 8 个词或 `focus` 超过 128 字节时，`focus.word_count` 会代替词语列表，请用户减少勾选或直接给出词语。打开设置、弹窗、待确认清单，阅读年度关键词，或从文件页查看当前分析范围外的原文时，工作台会省略 `focus`。每次切换文章或选词后都需要重新读取，即便 `version` 保持不变。

导入后就可以用 `search_documents(query="书店")` 找出正文含「书店」的文档。核对词频表的覆盖篇数时，先分析，再用 `search_documents(term="书店")` 查询实际分词命中的文档。两个条件每次选一个。

搜索结果中，`total` 是命中篇数，`documents` 中每篇只出现一次，包含标识、标题、日期、时刻、正文长度和片段。`title`、`date`、`time` 分别可为 `null`。有日期的原文按当地时间倒序排列，无日期的原文按导入顺序排在后面。用 `read_document` 和对应的 `document_id` 可以分段读完原文，保留换行。

搜索和阅读都可以把 `next_offset` 传给下一次调用的 `offset`，值为空时已到末尾。可以同时传 `expected_version` 核对上一次返回的 `version`。切换时段或替换文件后，若收到 `document_not_found`，请在当前范围重新搜索。查询保留窗口里的选中词和阅读位置。

## 接续操作

- 追加或移除文件后，若当前范围和参与分析的原文保持一致，已有词频和词云仍然可用。查看返回的 `analysis` 和 `output`，后续操作使用最新的 `version`。
- `get_state` 的 `analysis_settings` 包含最少出现次数 `min_occurrences` 和只读的最小词长 `min_word_length`。设置页编辑期间，Agent 读取的是已保存的值。
- `date_draft=true` 表示窗口里有尚未提交的日期。完成日期编辑或用 `set_scope` 选定有效范围后，可以继续分析、生成和导出。
- 操作失败时查看返回的 `message`，也可用 `get_state.error` 查看工作台的当前错误。生成和换色期间，请等待任务结束再应用或清除蒙版。
- 若操作因 `import_review` 或 `confirm_replace` 受阻，说明窗口里有用户手动发起的操作。等用户处理后重新调用 `get_state`，再核对目标和版本。
- 收到 `revision_changed` 时，读取最新状态，核对用户刚才的操作再继续。收到 `mask_changed` 时，重新预览蒙版。
- 收到 `busy` 时，通过 `get_state` 查看任务。断开客户端会结束本次等待，已提交的任务仍由窗口管理。重连后可以继续查看进度，或按任务号取消。
- 文件路径返回 `invalid_argument` 时，请检查是否使用本机绝对路径，导出时还要包含文件名。
