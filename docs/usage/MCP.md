# 让本机 Agent 操作拾言

Agent 和你共用当前窗口。你可以让它分析文章、试做文字蒙版，自己在窗口里换色，再让它导出你选好的那一版。

## 首次连接

1. 打开 **设置 → Agent 连接**，点击 **启用连接**。连接默认关闭。启用后，拾言随窗口启动本机服务，最小化时继续运行，关闭窗口时停止。
2. 按需选择 **导入素材**、**图片蒙版** 和 **导出词云** 三个文件夹。已有素材时，可以直接让 Agent 操作当前工作台。文件夹授权只控制文件读写。
3. 点击 **复制 MCP 配置**，粘贴到支持 Streamable HTTP 和自定义请求头的客户端。配置包含访问令牌，请只交给你信任的客户端。已配置其他服务器时，把 `wordkeep` 一项合并到原有的 `mcpServers` 中。
4. 返回工作台，让 Agent 读取当前状态。设置页或确认框打开时，受限操作和原因会列在 `unavailable` 中。

客户端若单独填写各项，地址为 `http://127.0.0.1:17942/mcp`，请求头名为 `Authorization`，值为 `Bearer ` 加上 **复制令牌** 得到的内容，中间有一个空格。复制出来的 JSON 结构如下。

```json
{
  "mcpServers": {
    "wordkeep": {
      "type": "http",
      "url": "http://127.0.0.1:17942/mcp",
      "headers": { "Authorization": "Bearer <访问令牌>" }
    }
  }
}
```

连接开关、令牌和授权文件夹保存在本机用户配置目录的 `agent.json`。**重置令牌** 后，旧令牌立即失效，请重新复制客户端配置。**关闭连接** 可以停止服务。若端口已占用，先确认哪个窗口启用了连接。

## 可以直接交给 Agent 的请求

> 先看当前窗口打开了什么。导入素材文件夹里的《游记.docx》，分析后列出出现最多的 20 个词。先给我看建议排除的词，等我确认后再改词表。

> 选中 2026 年 3 月的记录，分析后用加粗的「拾言」做文字蒙版。先给我看轮廓，再用实际词频生成一张词云给我看。

> 我手动换好了配色，请把当前这版导出为「三月.png」。如果重名，保留原文件并换个名字。

替换已有内容和挑选批量导入的文章时，拾言会在窗口中等你确认。词表修改会保存在本机，对以后导入的内容也生效。个人词典帮助识别专名，命中的整词跳过词长和最低次数限制。停用词按整词排除。恢复为普通词会将它从两张表中移出。

## 工具调用约定

先调用 `get_state`。表中标有「版本」的操作都要把上次结果中的 `version` 原样传给 `expected_version`。连续操作时使用每一步返回的新版本。取消任务单独使用 `task.id`。

| 工具 | 校验 | 参数和结果 |
| --- | --- | --- |
| `get_state` | 查询 | 当前素材、范围、分析、词表摘要、排版、成图、任务、受限原因和目录授权状态。传 `options=true` 还会列出字体和调色盘名称。 |
| `import_files` | 版本 | `paths` 为路径数组，相对于素材目录或位于其中的绝对路径。单个 JSONL 或 NDJSON 用 `mode="replace"`。TXT、MD、DOC、DOCX、ZIP 和递归读取的目录还可用 `mode="append"` 追加。 |
| `set_scope` | 版本 | 带日期记录可选 `kind="all"`，或用 `year` 选全年。`month` 和 `hour` 同时传年份和对应数值。`day` 传日期，`range` 传含首尾的 `start`、`end`。日期格式为 YYYY-MM-DD。 |
| `analyze` | 版本 | 分析当前范围，复用有效结果。`analysis="empty"` 表示已分析，符合筛选条件的词数为零。 |
| `list_terms` | 查询 | `query` 过滤词语，`sort_by` 可选 `occurrences`、`document_count`、`word`。默认按出现次数降序，`ascending=true` 改为升序。返回出现次数、覆盖篇数和词表归属。 |
| `get_word_lists` | 查询 | 用 `kind="dictionary"` 或 `"stopwords"` 分页读取一张全局词表，或传 `words` 数组查指定词的归属。导入前也可用。 |
| `set_word_membership` | 版本 | `words` 数组和 `target` 指定归属，可选 `dictionary`、`stopwords`、`normal`。默认预查，明确同意后传 `apply=true` 保存。生效词条变化后重新分析。 |
| `set_layout` | 版本 | 每次传一个 `key` 和 `value`。可选 `width`、`height`、`max_words`、`scale`、`font`、`colormap`。单独换色保留排版。蒙版决定画布尺寸。 |
| `preview_mask` | 查询 | `kind="text"` 传 `text`，可选 `font`、`width`、`height`、`font_size`、`bold`、`italic`。省略字号自动适配。`kind="image"` 传蒙版目录内的 `path`。返回轮廓缩略图、尺寸和 `digest`。 |
| `set_mask` | 版本 | 使用与预览相同的参数，可附 `digest` 校验轮廓。传 `kind="none"` 清除蒙版。变更后生成词云即可。 |
| `generate_cloud` | 版本 | 根据当前词频生成或复用成图，返回尺寸和排入词数。`thumbnail=true` 附 PNG 缩略图，`force=true` 重新排版。 |
| `export_png` | 版本 | `filename` 只填文件名。导出到授权目录，自动补齐 .png 后缀，重名返回 `file_exists`。 |
| `cancel_task` | 任务号 | 读取 `task.cancellable` 后，把该任务的 `task.id` 传给 `task_id`。任务停止后返回 `cancelled`。 |

词频和词表分页的 `offset` 从 0 开始，`limit` 默认 50，范围 1–500。工具会同时返回结构化内容和 JSON 文本。蒙版和成图缩略图的长边最多 640 像素。

## 接续操作

- 收到 `waiting` 时，请用户在当前窗口处理确认或导入清单，随后重新读取状态。
- 收到 `revision_changed` 时，读取最新状态，核对用户刚才的操作再继续。收到 `mask_changed` 时，重新预览蒙版。
- 收到 `busy` 时，通过 `get_state` 查看任务。断开客户端会结束本次等待，已提交的任务仍由窗口管理。重连后可以继续查看进度，或按任务号取消。
- 收到 `access_denied` 时，核对文件用途、授权目录和相对路径。窗口内的 **移除** 可以撤销对应目录的授权。
