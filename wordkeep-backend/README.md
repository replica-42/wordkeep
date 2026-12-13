# 拾言 · Wordkeep 后端

提供中文粗分词、词性与实体识别、词表过滤、词频聚合和 PNG 词云生成。
Qt 桌面客户端通过 `wordkeep_backend` 直接调用 Python API。

## 安装与开发

使用 uv 管理的 Python 3.14.10，包名为 `wordkeep-backend`，导入名为 `wordkeep_backend`。
以下命令在 `wordkeep-backend/` 下执行：

```sh
uv sync --locked
uv run --no-project --managed-python packaging/build.py prepare
uv run --locked pytest
uv run --locked ruff check src tests packaging data
uv run --locked ruff format --check src tests packaging data
uv run --locked mypy src
uv build
```

开发环境位于 `.venv/`，采用 `src` 布局和 editable 安装。
pytest 使用 `importlib` 模式导入已安装的包。真实模型测试使用本地资源；
`-m "not integration"` 仅运行单元测试。
测试按模块组织：`tests/core/` 覆盖功能模块，
`tests/packaging/` 与 `tests/data/` 分别验证构建和模型下载脚本；
`tests/test_package.py` 验证公共导入与 editable 安装。
依赖版本锁定于 `uv.lock`，默认索引为清华 PyPI 镜像。
`packaging/build.py prepare` 为开发环境安装 ExecuTorch CPU wheel，校验原始模型，
并把导出产物缓存到 `data/hanlp/executorch/`。模型导出依赖安装在独立的
`build/model-export-venv/`，下载缓存位于 `build/downloads/`。

- 运行：ExecuTorch、Tokenizers、wordcloud、Matplotlib、NumPy、Pillow。
- 导出：HanLP、PyTorch、Transformers 和 ExecuTorch 导出工具。
- 开发：pytest、Ruff、mypy、pre-commit。

## 模型和打包资源

`packaging/build.py` 负责模型准备、推理运行库和许可证收集。应用的打包入口和命令见 [Qt 客户端](../wordkeep-qt/README.md)。
发行包包含导出的推理模型、分词器和标签资源。

```sh
uv run --no-project --managed-python packaging/build.py clean
uv run --no-project --managed-python packaging/build.py clean --all
```

默认清理模型导出环境、下载缓存和检查缓存。`clean --all` 同时删除 `build/` 和 `dist/`。
两者均保留开发环境 `.venv/` 和 `data/hanlp/`。

| 目录 | 内容 |
| --- | --- |
| `src/wordkeep_backend/` | Python 功能模块 |
| `tests/` | pytest 回归测试 |
| `packaging/` | 模型准备脚本与许可证 |
| `data/model-manifest.json` | 原始模型下载地址和 SHA-256 校验值 |
| `data/download_models.py`、`data/export_models.py` | 原始模型下载与 ExecuTorch 导出 |
| `data/hanlp/` | 本地模型资源，按清单校验 |
| `build/` | 模型导出环境和中间文件 |
| `dist/*.whl`、`dist/*.tar.gz` | `uv build` 生成的 Python 包 |

## 分词与词频

`TextAnalyzer(config).analyze(posts)` 接收具有唯一 ID 和正文的 `Post` 序列。
调用方负责日期筛选。分析器按需加载模型，可顺序复用，每次分析独立计数。

Qt 桌面客户端直接调用 Python 的 `AnalysisRunner` 并行标注多批句子。
每次分析开始时，先按可用逻辑核心数的三分之二向下取整，默认上限为 16，
再按可用内存和实际批次数限制并发。显式传入的 `workers` 也受内存预算约束。
Windows 取可用物理内存和剩余可提交内存的较小值。查询失败时使用单进程。

每个实例都加载完整模型。当前 4096 词窗口的模型在加载时为编码和标注预分配约
1.40 GiB 工作区。[并发预算](src/wordkeep_backend/core/memory.py)按每个新实例
2 GiB 估算，另给系统留出 1 GiB。更新模型时应重新核对工作区大小和进程峰值。

每次分析遇到内存分配错误时，后端最多自动重试一次。并行分词会先关闭进程池，
等待子进程退出，再用单进程补算尚未返回结果的批次，后续批次继续串行处理。
从单进程开始的分析会释放原模型，重新加载完整模型并重试当前批次。
重试保留已完成的进度和结果，仍然失败时才向调用方报告错误。下次分析重新计算预算。
可复用同一个 `AnalysisRunner`，并用 `clear_cache()` 清理单进程推理缓存。

`AnalysisConfig` 对应 JSON 配置中的 `analysis`：

| 字段 | 用途 |
| --- | --- |
| `hanlp_home` | 模型资源根目录 |
| `dictionary_path` | UTF-8 个人词典文件 |
| `stopwords_path` | UTF-8 停用词文件 |
| `batch_size` | 每批推理句数 |
| `min_word_length` | 普通候选词的最少字符数 |
| `min_occurrences` | 普通词的最少出现次数 |
| `max_examples` | 每个词最多保留的去重例句数，允许为 0 |

直接构造配置时路径使用绝对 `Path`。`AnalysisConfig.from_mapping(values, base_dir=...)`
按指定根目录解析路径；`load_config(path)` 以 JSON 文件所在目录为基准。
词表每行一个条目，支持空文件。默认按配置路径读取词表。
Qt 客户端调用 `AnalysisRunner.analyze` 时通过 `word_lists` 传入本次分析的词表快照，
按个人词典、停用词的顺序提供两个 `frozenset[str]`。界面和分析任务使用同一份内容。

```python
from pathlib import Path
from wordkeep_backend import AnalysisConfig, Post, TextAnalyzer

config = AnalysisConfig(
    hanlp_home=Path("data/hanlp").resolve(),
    dictionary_path=Path("/path/to/wordlists/dict.txt"),
    stopwords_path=Path("/path/to/wordlists/stopwords.txt"),
    batch_size=32,
    min_word_length=2,
    min_occurrences=2,
    max_examples=3,
)
result = TextAnalyzer(config).analyze([
    Post("1", "喜欢咖啡，也喜欢上海图书馆。"),
    Post("2", "今天又喝了咖啡。"),
])
weights = result.frequencies
```

模型沿用 HanLP ELECTRA Small 权重，在 CPU 上执行 `tok/coarse`、`pos/ctb` 和
`ner/ontonotes`。分析器从 `hanlp_home/executorch/` 读取 `.pte`、分词器和标签资源。
如果之前选用手动复制的 HanLP 模型目录，可以重新选择发行包里的 `data/hanlp/` 或复制已导出的
`executorch/` 到所选目录。更换模型目录时重启工作进程。

个人词典优先保护完整条目，停用词按完整条目排除。普通候选接纳名词、动词、形容词、
外文词和名称类实体，按调用方传入的字符数和出现次数门槛筛选。词典条目可豁免这些门槛。
词典与实体采用完整、互不重叠的跨度计数。

`AnalysisResult` 包含：

- `frequencies`：词语到总出现次数的映射。
- `terms`：词语、总次数、出现博文数、来源、原文例句和对应的博文 ID，按总次数降序排列。
- `post_count`、`sentence_count`：处理的博文数与句子数。

## 词云生成

`generate_wordcloud(frequencies, config, *, mask=None)` 接收词频、`WordCloudConfig`
和可选的蒙版图片字节，返回 `WordCloudResult`：PNG 字节、实际宽高及已绘制词语。

`WordCloudConfig` 对应 JSON 配置中的 `wordcloud`：

| 字段 | 用途 |
| --- | --- |
| `font_path` | 系统字体或自定义字体文件路径 |
| `width` | 布局宽度 |
| `height` | 布局高度 |
| `max_words` | 最多尝试绘制的词数 |
| `colormap` | 配色名称 |
| `scale` | 大于等于 1 的有限倍率，支持小数 |
| `background_color` | PNG 背景色，可使用颜色名称或十六进制颜色 |
| `prefer_horizontal` | 介于 0 和 1 的横排偏好，1 为横排 |

```python
from pathlib import Path
from wordkeep_backend import WordCloudConfig, generate_wordcloud

cloud_config = WordCloudConfig(
    font_path=Path("/path/to/font.ttf"),
    width=1920,
    height=1080,
    max_words=400,
    colormap="ocean",
    scale=1.5,
    background_color="white",
    prefer_horizontal=1,
)
cloud = generate_wordcloud(result.frequencies, cloud_config)
Path("cloud.png").write_bytes(cloud.png)

cloud = generate_wordcloud(
    result.frequencies, cloud_config, mask=Path("mask.png").read_bytes()
)
```

`list_system_fonts()` 返回包含 `name` 和 `path` 的字体选项；`list_colormaps()` 返回配色列表。
`WordCloudConfig.from_mapping(values, base_dir=...)` 可读取宿主提供的配置；
`load_wordcloud_config(path)` 可读取调用方提供的完整 JSON 词云配置。

词云的背景色和横排偏好由调用方提供，字号采用 WordCloud 的布局行为。布局按词频降序、同频按词语排序，
实际绘制数量取决于画布空间。蒙版尺寸替代布局宽高，白色及完全透明区域留空。
导出宽高为布局尺寸乘以 `scale` 后取整数。
