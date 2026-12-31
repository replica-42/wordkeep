# 拾言 · Wordkeep

拾言是一款在本机分析中文文本的桌面应用。把日记、聊天记录或文章拖进窗口，就能看哪些词出现得最多，回到原文读上下文，再生成词云。

**[下载最新正式版](https://github.com/replica-42/wordkeep/releases/latest)** · [使用指南](docs/usage/Usage.md) · [连接本机 Agent](docs/usage/MCP.md) · [问题反馈](https://github.com/replica-42/wordkeep/issues)

| 系统 | 下载与安装 |
| --- | --- |
| Windows x64 | 下载 `win-x64.exe` 结尾的安装包并运行 |
| macOS 26 及以上，Apple Silicon | 打开 `mac-arm64.dmg`，将拾言拖入「应用程序」 |

从 0.5.1 或 1.0 预发布版升级时，先退出拾言，再直接安装新版。Windows 用户请保留旧版安装，由新安装程序完成升级。[查看 1.0.0 更新说明](release-notes/v1.0.0.md)

![拾言工作台左侧显示词频和原文片段，右侧展示生成的词云及排版设置](docs/usage/images/02-word-cloud.png)

## 第一次使用

1. **打开文件**。可混选 TXT、Markdown、Word（DOC、DOCX）和 JSONL、NDJSON 记录。文件夹和 ZIP 会递归读取普通文章。聊天记录需要整理时，可把[素材整理指令](docs/usage/LLM_USAGE.md)交给 AI 助手。
2. **分析词频**。选择全部内容、指定日期范围或无日期原文。点「原文数」查看包含这个词的文章。将专名加入个人词典，将想忽略的词加入停用词，再次分析即可看到变化。
3. **生成词云**。选择字体和配色，也可用文字或图片限定形状。单独换色会保留排版，满意后导出 PNG。

有日期的原文还可以生成[年度回顾和分享卡](docs/usage/Usage.md#4-查看年度回顾)。点击月份、日期或时段，能直接查看并分析这段时间的原文。

## 本地数据与助手

分词模型随桌面应用安装，词频分析和词云生成都在本机完成。关闭工作台后，拾言保留词表、设置、排版和已应用的文字蒙版。下次使用时重新导入原文，需要留存的图片请在关闭前导出。

MCP 默认随窗口启动，监听 `http://127.0.0.1:17942/mcp`。本机程序可直接读取工作区原文、修改词表和设置、生成并导出词云。助手发起的导入、替换和移除由助手确认，直接生效。在 **设置 → Agent 连接** 可更换端口或关闭服务。

想让助手接着操作当前窗口，可以在首页点 **导出安装包** 或 **复制安装指令**。[连接指南](docs/usage/MCP.md)介绍客户端安装方法，[江边手记](agent-eval/README.md)提供试用素材和示例问题。

## 从源码运行

在仓库根目录使用 uv。项目通过 `.python-version` 固定 Python 3.14.10。

```sh
uv sync --locked --inexact
uv pip install --no-deps --index-url https://download.pytorch.org/whl/cpu executorch==1.6.0
uv run --no-sync python -m tools.models.prepare
uv run --no-sync python -m wordkeep
```

首次准备模型会下载并校验资源，导出到 `resources/hanlp/executorch/`。后续启动直接执行最后一行。更新依赖时保留 `--inexact`，让 uv 保留单独安装的 CPU 推理运行库。

## 开发与验证

- [开发指南](docs/development.md)介绍工作台命令、用户目录、模型准备和两端打包。
- [分层与分包规范](docs/architecture.md)说明各层职责和公开入口。[Agent 接入](docs/agent-integration.md)说明窗口与 MCP 如何共用工作台。
- [视觉语言规约](docs/visual-language.md)定义字体、配色、布局和状态反馈。
- [测试指南](docs/testing.md)列出检查命令、窗口流程和失败截图位置。

```sh
uv run --no-sync python -m pytest -q
uv sync --locked --inexact --group packaging
uv run --no-sync python -m tools.bundle dist
```

安装包输出到 `dist/installer/`。Windows 构建需要安装 NSIS 并将 `makensis.exe` 加入 `PATH`。

## 许可

项目代码使用 [MIT 许可证](LICENSE)。内置阅读字体[思源宋体 CN](https://github.com/adobe-fonts/source-han-serif) 使用 [SIL Open Font License 1.1](resources/licenses/SourceHanSerifCN-OFL.txt)。

其他依赖和模型许可见
[Qt 许可声明](resources/licenses/qt/NOTICE.md)、
[图标许可声明](resources/licenses/Remix-Icon-NOTICE.txt)和
[第三方组件与模型声明](resources/licenses/THIRD_PARTY_NOTICES.md)。
