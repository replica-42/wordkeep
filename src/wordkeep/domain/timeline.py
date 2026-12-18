"""按作者本地日期筛选记录，汇总年度分布和分享卡摘句。"""

import re
from calendar import monthrange
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Literal

from wordkeep.engines.analysis import Term

from .records import Record, ordered_records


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

    def includes(self, record: Record) -> bool:
        """判断记录是否落在所选日期和时段内。"""
        return self.start <= record.day <= self.end and (
            self.hour is None
            or (record.local_time is not None and record.local_time.hour == self.hour)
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


def busiest(counts: tuple[int, ...]) -> int | None:
    """返回最高计数首次出现的下标，全为空时返回 None。

    >>> busiest((0, 4, 4))
    1
    >>> busiest((0, 0)) is None
    True
    """
    peak = max(counts, default=0)
    return counts.index(peak) if peak else None


@dataclass(frozen=True, slots=True)
class CalendarDay:
    """日历格的日期、以周一为起点的坐标、记录数与五档热度。"""

    day: date
    column: int
    row: int
    count: int
    level: int


@dataclass(frozen=True, slots=True)
class AnnualSummary:
    """单一回顾年份的原文和分布。月份从一月开始，小时从零点开始。"""

    year: int
    records: tuple[Record, ...]
    months: tuple[int, ...]
    hours: tuple[int, ...]
    days: tuple[CalendarDay, ...]

    @classmethod
    def for_year(cls, year: int, records: tuple[Record, ...]) -> AnnualSummary:
        """一次汇总指定年份，日期和月份包含所有记录，小时只计有时钟的记录。"""
        entries = tuple(r for r in records if r.day.year == year)
        if not entries:
            raise ValueError("该年没有记录")
        months = [0] * 12
        hours = [0] * 24
        counts: Counter[date] = Counter()
        for entry in entries:
            counts[entry.day] += 1
            months[entry.day.month - 1] += 1
            if entry.local_time is not None:
                hours[entry.local_time.hour] += 1
        peak = max(counts.values())
        start = date(year, 1, 1)
        days = []
        for index in range(date(year, 12, 31).timetuple().tm_yday):
            day = start + timedelta(days=index)
            column, row = divmod(index + start.weekday(), 7)
            count = counts[day]
            # 非空日期向上取整到 1 至 4 档，0 档只表示当天无记录。
            days.append(
                CalendarDay(day, column, row, count, (4 * count + peak - 1) // peak)
            )
        return cls(year, entries, tuple(months), tuple(hours), tuple(days))

    @property
    def active_days(self) -> int:
        """统计至少有一条记录的天数。"""
        return sum(d.count > 0 for d in self.days)

    @property
    def weeks(self) -> int:
        """返回日历需要的周列数，包含年初和年末的不完整周。"""
        return self.days[-1].column + 1

    @property
    def peak_month(self) -> int | None:
        """返回记录最多的月份，仅一个月有记录时省略月份比较。"""
        index = busiest(self.months)
        return (
            index + 1
            if index is not None and sum(bool(n) for n in self.months) > 1
            else None
        )

    @property
    def peak_hour(self) -> int | None:
        """返回记录最集中的小时，无时钟信息时返回 None。"""
        return busiest(self.hours)

    def excerpts(self, term: Term | None = None) -> tuple[Excerpt, ...]:
        """按原文顺序提供摘句，指定词语时只使用该词命中的记录。"""
        return tuple(
            Excerpt(r, _suggest(r.post.text, term.text if term else ""))
            for r in self.records
            if term is None or r.post.id in term.post_ids
        )


def _suggest(text: str, word: str) -> str:
    sentences = re.split(r"(?<=[。！？!?])|[\r\n]+", text)
    line = next((s.strip() for s in sentences if s.strip() and word in s), text.strip())
    start = max(0, min(line.find(word) - 20, len(line) - 72))
    return line[start : start + 72]


@dataclass(frozen=True, slots=True)
class Excerpt:
    """分享卡摘句候选，日期始终来自同一条原文。"""

    record: Record
    suggestion: str

    def select(
        self, quote: str = "", *, show_date: bool = True
    ) -> tuple[str, date | None]:
        """校验摘句是原文中不超过 72 字的连续片段，空输入使用推荐摘句。"""
        text = quote.strip() or self.suggestion
        if text not in self.record.post.text or len(text) > 72:
            raise ValueError("请从原文中选择不超过 72 个字。")
        return text, self.record.day if show_date else None


@dataclass(frozen=True, slots=True)
class Timeline:
    """按时间倒序的整份记录。分析范围与正在浏览的年度可以独立变化。"""

    records: tuple[Record, ...]
    period: AnalysisRange
    review: AnnualSummary
    selection: Selection | None = None

    @classmethod
    def start(cls, records: tuple[Record, ...]) -> Timeline:
        """每次导入都展示全部记录，默认回顾记录中最新的年份。"""
        if not records or len({r.post.id for r in records}) != len(records):
            raise ValueError("记录不能为空或包含重复标识")
        records = ordered_records(records)
        return cls(
            records,
            AnalysisRange(records[-1].day, records[0].day),
            AnnualSummary.for_year(records[0].day.year, records),
        )

    @property
    def years(self) -> tuple[int, ...]:
        """按由近到远的顺序列出有记录的年份。"""
        return tuple(dict.fromkeys(r.day.year for r in self.records))

    @property
    def visible(self) -> tuple[Record, ...]:
        """返回分析范围内的记录，顺序与原文列表一致。"""
        return tuple(r for r in self.records if self.period.includes(r))

    def set_year(self, year: int | None) -> Timeline:
        """返回包含目标年份全部日期的时间线，None 表示整个文件。"""
        if year is not None and year not in self.years:
            raise ValueError("该年没有记录")
        period = (
            AnalysisRange.year(year)
            if year is not None
            else AnalysisRange(self.records[-1].day, self.records[0].day)
        )
        return replace(self, period=period, selection=None)

    def select(self, kind: str, key: str) -> Timeline:
        """按回顾年份设置时段，重复选择同一时段保持选中。"""
        selected = select_period(self.review.year, kind, key)
        if not any(selected.period.includes(r) for r in self.review.records):
            raise ValueError("该时段没有记录")
        return replace(self, selection=selected, period=selected.period)
