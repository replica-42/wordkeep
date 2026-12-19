"""规范化外部标识，按当地时间稳定排序。"""

from datetime import date, time

from wordkeep.domain.sources.document import Document


def external_id(value: object) -> str | None:
    """将可用的外部标识统一为字符串，保留重复值供定位来源。"""
    if type(value) is int or isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value if isinstance(value, str) and value.strip() else None


def ordered_records(records: tuple[Document, ...]) -> tuple[Document, ...]:
    """按当地日期和时刻倒序排列，时间相同的行保留输入顺序。"""

    def local_key(document: Document) -> tuple[date, time]:
        """只有日期的原文按当天零点排序，统计时仍保留原始精度。"""
        stamp = document.require_time()
        return stamp.day, stamp.clock or time.min

    return tuple(sorted(records, key=local_key, reverse=True))
