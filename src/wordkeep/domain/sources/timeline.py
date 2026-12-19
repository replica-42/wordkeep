"""按原文的本地日期筛选记录，独立切换分析时段和回顾年份。"""

from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date
from functools import cached_property
from typing import Literal

from wordkeep.domain.sources.annual import AnnualSummary
from wordkeep.domain.sources.document import Document
from wordkeep.domain.sources.records import ordered_records


class EmptyPeriodError(ValueError):
    """时段格式有效，但该时段内没有可分析的记录。"""


@dataclass(frozen=True, slots=True)
class AnalysisRange:
    """分析范围包含起止日期。按小时筛选时排除只有日期的记录。"""

    start: date
    end: date
    hour: int | None = None

    def __post_init__(self) -> None:
        """拒绝逆序日期和无效小时。"""
        if self.start > self.end:
            raise ValueError("起始日期晚于结束日期")
        if self.hour is not None and (
            type(self.hour) is not int or not 0 <= self.hour < 24
        ):
            raise ValueError("小时无效")

    @classmethod
    def year(cls, year: int, hour: int | None = None) -> AnalysisRange:
        """返回指定年份的全年范围，可限制到每天的同一小时。"""
        return cls(date(year, 1, 1), date(year, 12, 31), hour)

    def includes(self, record: Document) -> bool:
        """判断记录是否落在所选日期和时段内，首尾两天都计入范围。

        只有日期的记录参与按天筛选。按小时筛选时，午夜需要明确的时钟。

        >>> from datetime import time
        >>> from pathlib import Path
        >>> from wordkeep.domain.sources import DocumentOrigin, DocumentTime
        >>> from wordkeep.engines.analysis import Post
        >>> post, day = Post("1", "夜读"), date(2025, 1, 1)
        >>> midnight = AnalysisRange.year(2025, hour=0)
        >>> origin = DocumentOrigin(Path("札记.txt"))
        >>> midnight.includes(Document(post, origin))
        False
        >>> midnight.includes(Document(post, origin, timestamp=DocumentTime(day)))
        False
        >>> clock = DocumentTime(day, time(0))
        >>> midnight.includes(Document(post, origin, timestamp=clock))
        True
        """
        stamp = record.timestamp
        if stamp is None or not self.start <= stamp.day <= self.end:
            return False
        return self.hour is None or (
            stamp.clock is not None and stamp.clock.hour == self.hour
        )


@dataclass(frozen=True, slots=True)
class Selection:
    """从年度图表选中的时段，保留选择类型以便区分日期输入与图表操作。"""

    kind: Literal["month", "day", "hour"]
    period: AnalysisRange


def select_period(year: int, kind: str, key: str) -> Selection:
    """将图表标识转换为日期范围，包括闰年二月的最后一天。

    >>> select_period(2024, "month", "2").period.end
    datetime.date(2024, 2, 29)
    """
    if type(year) is not int or not isinstance(key, str):
        raise ValueError("无效的年度时段")
    if kind == "day":
        day = date.fromisoformat(key)
        if day.year == year:
            return Selection("day", AnalysisRange(day, day))
    index = int(key) if key.isdecimal() else -1
    if kind == "hour" and 0 <= index < 24:
        return Selection("hour", AnalysisRange.year(year, index))
    if kind == "month" and 1 <= index <= 12:
        first = date(year, index, 1)
        return Selection(
            "month", AnalysisRange(first, first.replace(day=monthrange(year, index)[1]))
        )
    raise ValueError("无效的年度时段")


@dataclass(frozen=True)
class Timeline:
    """按时间倒序的整份记录。分析范围与正在浏览的年度可以独立变化。"""

    records: tuple[Document, ...]
    period: AnalysisRange
    review: AnnualSummary
    selection: Selection | None = None

    @classmethod
    def start(cls, records: tuple[Document, ...]) -> Timeline:
        """每次导入都展示全部记录，默认回顾记录中最新的年份。"""
        if not records or len({r.post.id for r in records}) != len(records):
            raise ValueError("记录不能为空或包含重复标识")
        records = ordered_records(records)
        return cls(
            records,
            AnalysisRange(
                records[-1].require_time().day, records[0].require_time().day
            ),
            AnnualSummary.for_year(records[0].require_time().day.year, records),
        )

    @cached_property
    def years(self) -> tuple[int, ...]:
        """按由近到远的顺序列出有记录的年份。"""
        return tuple(dict.fromkeys(r.require_time().day.year for r in self.records))

    # 每次进度通知都可能读取范围篇数。同一条不可变时间线只筛选一次。
    @cached_property
    def visible(self) -> tuple[Document, ...]:
        """返回分析范围内的记录，顺序与原文列表一致。"""
        return tuple(r for r in self.records if self.period.includes(r))

    def set_year(self, year: int | None) -> Timeline:
        """返回包含目标年份全部日期的时间线，None 表示整个文件。"""
        if year is not None and year not in self.years:
            raise ValueError("该年没有记录")
        period = (
            AnalysisRange.year(year)
            if year is not None
            else AnalysisRange(
                self.records[-1].require_time().day, self.records[0].require_time().day
            )
        )
        return replace(self, period=period, selection=None)

    def select(self, kind: str, key: str, *, year: int | None = None) -> Timeline:
        """校验整段选择后一起返回回顾和分析范围，省略年份时沿用当前回顾。"""
        year = self.review.year if year is None else year
        if year not in self.years:
            raise ValueError("该年没有记录")
        selected = select_period(year, kind, key)
        review = self.review
        if year != review.year:
            review = AnnualSummary.for_year(year, self.records)
        if not any(selected.period.includes(r) for r in review.records):
            raise EmptyPeriodError("该时段没有记录")
        if review is self.review and selected == self.selection:
            return self
        return replace(self, review=review, selection=selected, period=selected.period)
