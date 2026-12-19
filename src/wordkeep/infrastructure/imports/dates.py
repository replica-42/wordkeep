"""按原文当地时间解析记录字段、Markdown 元数据和普通文章文件名。"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time

_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[ T](?:[01]\d|2[0-3]):[0-5]\d"
    r"(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?",
    re.ASCII,
)
_PREFIX = re.compile(r"\d{4}-\d{2}-\d{2}(?!\d)", re.ASCII)


@dataclass(frozen=True, slots=True)
class SourceTime:
    """保留输入格式和时区偏移，日期与时钟取原文中的当地值。"""

    raw: str
    day: date
    local_time: time | None


def parse_time(value: object) -> SourceTime:
    """解析完整日期或带时刻的日期，区分只有日期与明确的午夜。

    >>> parse_time("2024-02-29").local_time is None
    True
    >>> local = parse_time("2024-02-29T00:15+08:00")
    >>> local.day.isoformat(), local.local_time.hour
    ('2024-02-29', 0)
    """
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("请使用 YYYY-MM-DD 或 ISO 日期时间")
    local = datetime.fromisoformat(value)
    clock = local.time() if len(value) > 10 else None
    return SourceTime(value, local.date(), clock)


def filename_time(name: str) -> SourceTime | None:
    """只读取文件名开头的完整日期，正文、父目录和文件属性不参与判断。

    >>> filename_time("2026-05-01 游记.txt").raw
    '2026-05-01'
    >>> filename_time("游记 2026-05-01.txt") is None
    True
    """
    match = _PREFIX.match(name)
    if not match:
        return None
    try:
        return parse_time(match.group())
    except ValueError as error:
        raise ValueError(
            f"文件名中的日期「{match.group()}」无效，请检查年月日。"
        ) from error
