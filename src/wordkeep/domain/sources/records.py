"""为逐行导入的原文分配标识，按当地时间稳定排序。"""

from datetime import date, time

from wordkeep.domain.sources.document import Document


def external_id(value: object) -> str | None:
    """将可用的外部标识统一为字符串，保留重复值供定位来源。"""
    if type(value) is int or isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value if isinstance(value, str) and value.strip() else None


def record_id(value: object, line: int, used: set[str]) -> str:
    """优先保留已有标识，重复或缺失时按行号生成稳定且唯一的标识。

    >>> record_id(5.0, 2, set())
    '5'
    >>> record_id(5, 2, {"5", "line:2"})
    '_line:2'
    """
    identifier = external_id(value)
    if identifier is not None and identifier not in used:
        return identifier
    key = f"line:{line}"
    while key in used:
        key = "_" + key
    return key


def ordered_records(records: tuple[Document, ...]) -> tuple[Document, ...]:
    """按当地日期和时刻倒序排列，时间相同的行保留输入顺序。"""

    def local_key(document: Document) -> tuple[date, time]:
        """只有日期的原文按当天零点排序，统计时仍保留原始精度。"""
        stamp = document.require_time()
        return stamp.day, stamp.clock or time.min

    return tuple(sorted(records, key=local_key, reverse=True))
