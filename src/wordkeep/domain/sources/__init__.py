"""统一保存原文、来源和可选时间，维护文件清单、选择范围和年度统计。

原文
    Document(post, origin, title=None, timestamp=None, location="") 持有正文、
    来源、可选标题、可选时间和展示路径。DocumentOrigin 保存实际路径、ZIP 成员名
    或行号、外部标识。DocumentTime(day, clock=None, raw="") 保留日期精度与原文时间。
    正文和内部标识只存于 Post，分词引擎直接读取 Post。无日期时 timestamp 为 None，
    只有日期时 clock 为 None。日历统计所有带日期的原文，小时统计只计明确的时刻，
    包括明确写出的午夜。日期与小时都按原文当地时间计算。

导入清单
    normalize 统一换行并检查空白和二进制内容。
    ArticleIndex.classify 返回 Candidate，用 ImportKind 区分新增、已有来源和
    重复正文。每行的 Candidate.documents 保存一篇普通文章或一份记录文件中的
    多条记录。读取失败的行标记为 ERROR。Batch.selected 给出从 0 开始的可选
    行号。Batch.pick 按扫描顺序展开所选文件的全部原文。

    >>> from pathlib import Path
    >>> from wordkeep.engines.analysis import Post
    >>> note = Document(Post("1", "雨后散步"), DocumentOrigin(Path("随笔.txt")))
    >>> other = Document(Post("2", "雨后散步"), DocumentOrigin(Path("摘抄.txt")))
    >>> index = ArticleIndex((note,))
    >>> index.classify(note).kind is ImportKind.EXISTING
    True
    >>> index.classify(other).kind is ImportKind.DUPLICATE
    True

集合与范围
    DocumentCollection.build(items) 校验内部标识、普通文件来源和正文。documents
    包含全部原文，visible 按 Scope.ALL、Scope.UNDATED 或 AnalysisRange 筛选。
    有日期的原文按当地时间倒序排列，同一时刻保留导入顺序。无日期的原文按导入顺序
    排在其后。Timeline 只引用有日期的原文，按需计算年份、日期跨度和年度统计。
    Scope.ALL 包含无日期原文，Scope.UNDATED 只选无日期原文。日期范围包含首尾日期，
    即使覆盖最早到最晚的日期，也只选带日期的原文。按小时筛选还要求有具体时刻。

    >>> collection = DocumentCollection.build((note,))
    >>> collection.scope is Scope.ALL and collection.timeline is None
    True
    >>> collection.select(Scope.UNDATED).visible == (note,)
    True
    >>> from datetime import date
    >>> day = date(2026, 3, 1)
    >>> entry = Document(
    ...     Post("2", "清晨读书"),
    ...     DocumentOrigin(Path("日记.jsonl"), line=1),
    ...     timestamp=DocumentTime(day),
    ... )
    >>> mixed = DocumentCollection.build((note, entry))
    >>> mixed.visible == (entry, note)
    True
    >>> mixed.select(AnalysisRange(day, day)).visible == (entry,)
    True

时间与年度
    external_id 规范化外部标识，ordered_records 按当地时间排序。
    select_period(year, kind, key) 将图表选择转为 Selection。
    图表时段有效但没有原文时，集合筛选抛出 EmptyPeriodError。
    AnnualSummary.for_year 汇总年内记录，days 中每个 CalendarDay 包含日期、
    日历位置、记录数和颜色等级。excerpts 返回含原文与建议摘句的 Excerpt 元组。
"""

from wordkeep.domain.sources.annual import AnnualSummary, CalendarDay, Excerpt
from wordkeep.domain.sources.articles import (
    ArticleIndex,
    Batch,
    Candidate,
    ImportKind,
    normalize,
)
from wordkeep.domain.sources.collection import DocumentCollection
from wordkeep.domain.sources.document import Document, DocumentOrigin, DocumentTime
from wordkeep.domain.sources.records import external_id, ordered_records
from wordkeep.domain.sources.timeline import (
    AnalysisRange,
    AnalysisScope,
    EmptyPeriodError,
    Scope,
    Selection,
    Timeline,
    select_period,
)

__all__ = [
    "AnalysisRange",
    "AnalysisScope",
    "Scope",
    "AnnualSummary",
    "ArticleIndex",
    "Batch",
    "CalendarDay",
    "Candidate",
    "Document",
    "DocumentCollection",
    "DocumentOrigin",
    "DocumentTime",
    "EmptyPeriodError",
    "Excerpt",
    "ImportKind",
    "Selection",
    "Timeline",
    "external_id",
    "normalize",
    "ordered_records",
    "select_period",
]
