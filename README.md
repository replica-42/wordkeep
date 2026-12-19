# 拾言 · Wordkeep

从聊天记录、日记或文章中提取词语，阅读原文，生成词云。

[阅读使用指南](docs/usage/Usage.md)，了解如何混合导入文章和记录、按日期筛选原文、生成和导出词云，以及查看年度回顾。

[连接本机 Agent](docs/usage/MCP.md)，让支持 MCP 的客户端在当前窗口检索和阅读原文、追加内容、查看来源文件、按篇或按文件移除原文、调整最少出现次数、分析文本、编辑词表和应用蒙版、生成并导出词云。

首页可 **导出安装包**，也可 **复制安装指令** 发给本机助手。MCP 默认随拾言窗口启动，本机客户端可直接连接 `http://127.0.0.1:17942/mcp`。在 **设置 → Agent 连接** 中可更换端口或关闭服务。仓库中的 [SKILL.md](src/wordkeep/agent/plugins/skills/wordkeep/SKILL.md) 和[插件模板](src/wordkeep/agent/plugins/templates/)随应用分发。

[用 AI 整理词云素材](docs/usage/LLM_USAGE.md)。复制指令给 AI 助手，它会根据原文是否带日期，选择 JSONL 或普通文章格式。

- [桌面界面](src/wordkeep/qt/) 使用 PySide6 和 Qt Quick，通过[工作台](src/wordkeep/application/)完成导入、分析和导出。
- [计算引擎](src/wordkeep/engines/) 提供分词、词频统计和词云生成的 Python API。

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
- [分层与分包规范](docs/architecture.md)说明各层职责和公开入口。[视觉语言规约](docs/visual-language.md)定义字体、配色、布局和状态反馈。
- [测试指南](docs/testing.md)列出检查命令、窗口流程和失败截图位置。

```sh
uv run --no-sync python -m pytest -q
uv sync --locked --inexact --group packaging
uv run --no-sync python -m tools.bundle dist
```

安装包输出到 `dist/installer/`。macOS 使用 Apple Silicon，Windows x64 需要安装 NSIS 并将 `makensis.exe` 加入 `PATH`。

## 许可

项目代码使用 [MIT 许可证](LICENSE)。依赖和模型许可见
[Qt 许可声明](resources/licenses/qt/NOTICE.md)、
[图标许可声明](resources/licenses/Remix-Icon-NOTICE.txt)和
[第三方组件与模型声明](resources/licenses/THIRD_PARTY_NOTICES.md)。
