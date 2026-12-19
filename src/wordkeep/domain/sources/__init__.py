"""统一保存原文、来源和可选时间，维护文件清单、选择范围和年度统计。

原文
    Document(post, origin, title=None, timestamp=None, location="") 持有正文、
    来源、可选标题、可选时间和展示路径。DocumentOrigin 保存实际路径、ZIP 成员名
    或行号、外部标识。DocumentTime(day, clock=None, raw="") 保留日期精度与原文时间。
    无日期时 timestamp 为 None，只有日期时 clock 为 None。

普通文件
    normalize 统一换行并检查空白和二进制内容。
    ArticleIndex.classify 返回 Candidate，用 ImportKind 区分新增、已有来源和
    重复正文。读取失败的行标记为 ERROR。Batch.selected 给出可选行号，从 0
    开始。Batch.pick 按扫描顺序取出所选文章，merge_articles 校验标识、来源和正文。

    >>> from pathlib import Path
    >>> from wordkeep.engines.analysis import Post
    >>> note = Document(Post("1", "雨后散步"), DocumentOrigin(Path("随笔.txt")))
    >>> other = Document(Post("2", "雨后散步"), DocumentOrigin(Path("摘抄.txt")))
    >>> index = ArticleIndex((note,))
    >>> index.classify(note).kind is ImportKind.EXISTING
    True
    >>> index.classify(other).kind is ImportKind.DUPLICATE
    True

记录
    external_id 规范化外部标识，record_id 分配唯一标识，ordered_records 按当地时间排序。
    Timeline.start(records) 默认展示全部原文，回顾最新年份。visible 给出当前
    AnalysisRange 内的记录。select_period(year, kind, key) 将图表选择转为
    Selection。Timeline.select(kind, key, year=...) 生成同时更新回顾年份和时段的
    时间线，省略 year 使用当前回顾年份。时段有效但没有记录时抛出 EmptyPeriodError。
    AnnualSummary.for_year 汇总年内记录，days 中每个 CalendarDay 包含日期、
    日历位置、记录数和颜色等级。excerpts 返回含原文与建议摘句的 Excerpt 元组。
"""

from wordkeep.domain.sources.annual import AnnualSummary, CalendarDay, Excerpt
from wordkeep.domain.sources.articles import (
    ArticleIndex,
    Batch,
    Candidate,
    ImportKind,
    merge_articles,
    normalize,
)
from wordkeep.domain.sources.document import Document, DocumentOrigin, DocumentTime
from wordkeep.domain.sources.records import external_id, ordered_records, record_id
from wordkeep.domain.sources.timeline import (
    AnalysisRange,
    EmptyPeriodError,
    Selection,
    Timeline,
    select_period,
)

__all__ = [
    "AnalysisRange",
    "AnnualSummary",
    "ArticleIndex",
    "Batch",
    "CalendarDay",
    "Candidate",
    "Document",
    "DocumentOrigin",
    "DocumentTime",
    "EmptyPeriodError",
    "Excerpt",
    "ImportKind",
    "Selection",
    "Timeline",
    "external_id",
    "merge_articles",
    "normalize",
    "ordered_records",
    "record_id",
    "select_period",
]
