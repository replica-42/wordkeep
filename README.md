# 拾言 · Wordkeep

从聊天记录、日记或文章中提取词语，阅读原文，生成词云。

[阅读使用指南](docs/usage/Usage.md)，了解如何导入带日期的记录、粘贴或批量追加文章、生成和导出词云，以及查看年度回顾。

[用 AI 整理词云素材](docs/usage/LLM_USAGE.md)。复制指令给 AI 助手，它会根据原文是否带日期，选择 JSONL 或普通文章格式。

- [wordkeep-qt](wordkeep-qt/README.md) 提供 PySide6 Qt Quick 桌面客户端和 macOS、Windows 安装包构建入口。
- [wordkeep-backend](wordkeep-backend/README.md) 提供分词、词频统计和词云生成的 Python API，由 Qt 客户端直接调用。

## 开发

开发和评审桌面界面时，请遵循[视觉语言规约](docs/visual-language.md)。其中列出了字体、配色、布局、文案和状态反馈的维护约定。

使用 uv 管理的 Python 3.14.10。在仓库根目录执行以下命令准备模型并启动 Qt 客户端。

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
