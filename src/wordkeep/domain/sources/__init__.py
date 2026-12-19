"""维护普通文章与带日期记录的身份、选择范围和年度统计。

文章
    Article 保存文件来源与导入时的正文。normalize 统一换行并检查容量。
    ArticleIndex.classify 返回 Candidate，用 ImportKind 区分新增、已有来源和
    重复正文。读取失败的行标记为 ERROR。Batch.selected 给出可选行号，从 0
    开始。Batch.pick 按扫描顺序取出所选文章，merge_articles 追加并校验
    总篇数上限 MAX_FILES 和总字符数上限 MAX_TEXT。

    >>> from pathlib import Path
    >>> from wordkeep.engines.analysis import Post
    >>> note = Article(Post("1", "雨后散步"), "随笔.txt", "", (Path("随笔.txt"), ""))
    >>> other = Article(Post("2", "雨后散步"), "摘抄.txt", "", (Path("摘抄.txt"), ""))
    >>> index = ArticleIndex((note,))
    >>> index.classify(note).kind is ImportKind.EXISTING
    True
    >>> index.classify(other).kind is ImportKind.DUPLICATE
    True

记录
    record_id 生成唯一标识，ordered_records 按原文时间倒序排列 Record。
    Timeline.start(records) 默认展示全部原文，回顾最新年份。visible 给出当前
    AnalysisRange 内的记录。select_period(year, kind, key) 将图表选择转为
    Selection。Timeline.select(kind, key, year=...) 生成同时更新回顾年份和时段的
    时间线，省略 year 使用当前回顾年份。时段有效但没有记录时抛出 EmptyPeriodError。
    AnnualSummary.for_year 汇总年内记录，days 中每个 CalendarDay 包含日期、
    日历位置、记录数和颜色等级。excerpts 返回含原文与建议摘句的 Excerpt 元组。
"""

from wordkeep.domain.sources.annual import AnnualSummary, CalendarDay, Excerpt
from wordkeep.domain.sources.articles import (
    MAX_FILES,
    MAX_TEXT,
    Article,
    ArticleIndex,
    Batch,
    Candidate,
    ImportKind,
    merge_articles,
    normalize,
)
from wordkeep.domain.sources.records import Record, ordered_records, record_id
from wordkeep.domain.sources.timeline import (
    AnalysisRange,
    EmptyPeriodError,
    Selection,
    Timeline,
    select_period,
)

__all__ = [
    "MAX_FILES",
    "MAX_TEXT",
    "AnalysisRange",
    "AnnualSummary",
    "Article",
    "ArticleIndex",
    "Batch",
    "CalendarDay",
    "Candidate",
    "EmptyPeriodError",
    "Excerpt",
    "ImportKind",
    "Record",
    "Selection",
    "Timeline",
    "merge_articles",
    "normalize",
    "ordered_records",
    "record_id",
    "select_period",
]
