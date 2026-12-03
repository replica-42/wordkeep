# 拾言 · Wordkeep Qt

独立的 PySide6 Qt Quick 桌面客户端，沿用拾言的双栏工作台、浅灰绿配色和年度回顾排版。
客户端使用 `PySide6-Essentials`，直接导入 `wordkeep_backend`，
在后台运行分析和词云生成。词频和年度关键词通过共享后端的 `AnalysisRunner`
复用同一个 ExecuTorch 进程池。分析批量指每个模型实例接收的句数。

## 启动

在本目录运行以下命令。项目使用 uv 管理的 Python 3.14.10。

```sh
uv sync --locked
uv pip install --no-deps --index-url https://download.pytorch.org/whl/cpu executorch==1.6.0
uv run --no-sync wordkeep-qt
```

第二条命令仅安装 ExecuTorch CPU 运行库。重新执行 `uv sync` 后，需要再执行
这条命令。应用默认从同一仓库的 `wordkeep-backend/data/hanlp` 加载模型资源。
如果该目录尚无 `executorch/encode.pte`，先在后端目录准备模型。

```sh
cd ../wordkeep-backend
uv sync --locked
uv run --no-project --managed-python packaging/build.py prepare
```

准备完成后回到本目录，运行 `uv run --no-sync wordkeep-qt`。
可以在分析设置中指定其他模型资源目录。

## 界面结构

- `src/wordkeep_qt/qml/` 包含工作台、词云、年度回顾、设置、分享卡和文件对话框。共用的颜色、字号和尺寸定义在 `Theme.qml`。
- `controller.py` 向 QML 暴露工作台状态和操作。分页和筛选、词云参数、年度统计、个人词典与设置分别在对应的 Python 模块处理。
- 客户端继续使用相同的应用数据目录、分析设置和词表。Qt Quick 分栏使用自己的布局状态。

发行时从 `wordkeep_qt/qml/Main.qml` 加载界面，QML 文件和素材随 Python wheel 一起分发。

在本目录可运行 `uv run --no-sync python -m unittest discover -s tests`，
检查 QML 工作台、导入和设置交互。

## 已接入的功能

- 左栏导入 JSONL 或 NDJSON，按日期筛选并分页浏览博文。分析后可以搜索、排序词频，查看高亮例句并把词加入词表。
- 右栏调整字体、配色、画布及蒙版，按适应窗口、100% 或 50% 缩放，导出 PNG。参数变化后会标记旧预览。
- 年度回顾展示本年的日历热力图、发博时钟和关键词。选择图表数据或关键词原文时会联动左栏，也可以预览及导出分享卡。
- 在工作区内切换分析设置、个人词典、停用词及应用维护。设置支持修改日志级别、重置面板布局和打开应用数据目录。

应用在系统的 `Wordkeep Qt` 应用数据目录保存窗口布局、分析设置和词表。
原型已在 macOS arm64 验证。Windows 界面与桌面发行包尚未验证。
工具栏使用现有项目中的 Remix Icon 图标。分享卡和应用图标使用 Wordkeep 原有素材。
