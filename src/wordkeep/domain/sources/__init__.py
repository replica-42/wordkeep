"""维护普通文章与带日期记录的身份、选择范围和年度统计。

文章
    Article 保存文件来源与导入时的正文。normalize 统一换行并检查容量。
    ArticleIndex 先按来源跳过已有文件，再跳过重复正文。Batch.pick
    按扫描顺序取出选中的文件，merge_articles 追加并校验整批容量。

记录
    record_id 生成唯一标识，ordered_records 按原文时间倒序排列 Record。
    Timeline.start(records) 创建时间线，visible 给出当前 AnalysisRange 内的
    记录。select 按回顾年份选择时段，有效时段缺少记录时抛出 EmptyPeriodError。
    AnnualSummary.for_year 返回日历、月份和小时统计，excerpts 提供原文摘句。

    >>> from pathlib import Path
    >>> from wordkeep.engines.analysis import Post
    >>> note = Article(Post("1", "雨后散步"), "随笔.txt", "", (Path("随笔.txt"), ""))
    >>> note.source in ArticleIndex((note,))
    True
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
