"""从同一年份的记录计算发布分布、日历热度与原文摘句。"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from wordkeep.domain.sources.document import Document
from wordkeep.engines.analysis import Term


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
    records: tuple[Document, ...]
    months: tuple[int, ...]
    hours: tuple[int, ...]
    days: tuple[CalendarDay, ...]

    @classmethod
    def for_year(cls, year: int, records: tuple[Document, ...]) -> AnnualSummary:
        """汇总指定年份，日期和月份包含所有记录，小时只计有时钟的记录。

        >>> from datetime import time
        >>> from pathlib import Path
        >>> from wordkeep.domain.sources import DocumentOrigin, DocumentTime
        >>> from wordkeep.engines.analysis import Post
        >>> day = date(2024, 2, 29)
        >>> path = Path("日记.jsonl")
        >>> morning = Document(
        ...     Post("1", "早读"),
        ...     DocumentOrigin(path, line=1),
        ...     timestamp=DocumentTime(day, time(7)),
        ... )
        >>> note = Document(
        ...     Post("2", "散步"),
        ...     DocumentOrigin(path, line=2),
        ...     timestamp=DocumentTime(day),
        ... )
        >>> review = AnnualSummary.for_year(2024, (morning, note))
        >>> len(review.days), review.active_days, review.months[1], sum(review.hours)
        (366, 1, 2, 1)
        """
        entries = []
        months = [0] * 12
        hours = [0] * 24
        counts: Counter[date] = Counter()
        for entry in records:
            stamp = entry.timestamp
            if stamp is None or stamp.day.year != year:
                continue
            entries.append(entry)
            counts[stamp.day] += 1
            months[stamp.day.month - 1] += 1
            if stamp.clock is not None:
                hours[stamp.clock.hour] += 1
        if not entries:
            raise ValueError("该年没有记录")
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
        return cls(year, tuple(entries), tuple(months), tuple(hours), tuple(days))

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
    """优先截取首个命中句，以关键词前约二十个字符为起点，最多取七十二字。"""
    sentences = re.split(r"(?<=[。！？!?])|[\r\n]+", text)
    line = next((s.strip() for s in sentences if s.strip() and word in s), text.strip())
    start = max(0, min(line.find(word) - 20, len(line) - 72))
    return line[start : start + 72]


@dataclass(frozen=True, slots=True)
class Excerpt:
    """分享卡摘句候选，日期始终来自同一条原文。"""

    record: Document
    suggestion: str

    def select(
        self, quote: str = "", *, show_date: bool = True
    ) -> tuple[str, date | None]:
        """校验摘句是原文中不超过 72 字的连续片段，空输入使用推荐摘句。

        返回摘句与原文日期，show_date=False 时日期为 None。

        >>> from pathlib import Path
        >>> from wordkeep.domain.sources import DocumentOrigin, DocumentTime
        >>> from wordkeep.engines.analysis import Post
        >>> origin = DocumentOrigin(Path("日记.jsonl"), line=1)
        >>> note = Document(
        ...     Post("1", "雨后散步。"),
        ...     origin,
        ...     timestamp=DocumentTime(date(2025, 3, 1)),
        ... )
        >>> (excerpt,) = AnnualSummary.for_year(2025, (note,)).excerpts()
        >>> excerpt.select("散步", show_date=False)
        ('散步', None)
        >>> excerpt.select("雨中散步")
        Traceback (most recent call last):
            ...
        ValueError: 请从原文中选择不超过 72 个字。
        """
        text = quote.strip() or self.suggestion
        if text not in self.record.post.text or len(text) > 72:
            raise ValueError("请从原文中选择不超过 72 个字。")
        return text, self.record.require_time().day if show_date else None
