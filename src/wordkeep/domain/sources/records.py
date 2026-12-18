"""带时间记录的原始时间、唯一标识和本地日期。"""

from dataclasses import dataclass
from datetime import date, time

from wordkeep.engines.analysis import Post


@dataclass(frozen=True, slots=True)
class Record:
    """保留作者写下的时间。只有日期时，local_time 为空，区别于午夜。"""

    post: Post
    created_at: str
    day: date
    local_time: time | None = None


def record_id(value: object, line: int, used: set[str]) -> str:
    """优先保留已有标识，重复或缺失时按行号生成稳定且唯一的标识。

    >>> record_id(5.0, 2, set())
    '5'
    >>> record_id(5, 2, {"5", "line:2"})
    '_line:2'
    """
    if type(value) is int or isinstance(value, float) and value.is_integer():
        value = str(int(value))
    if isinstance(value, str) and value.strip() and value not in used:
        return value
    key = f"line:{line}"
    while key in used:
        key = "_" + key
    return key


def ordered_records(records: tuple[Record, ...]) -> tuple[Record, ...]:
    """按记录的本地日期和时钟倒序排列，时间相同的行保留输入顺序。"""
    return tuple(
        sorted(records, key=lambda r: (r.day, r.local_time or time.min), reverse=True)
    )
