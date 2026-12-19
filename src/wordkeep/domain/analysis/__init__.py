"""描述分析请求、结果有效性与工作区内的结果复用。

AnalysisInputs 冻结筛选配置和两张词表。AnalysisRequest 绑定工作台标识、来源版本、
分析版本、范围、有序正文与年度标记。AnalysisScope 可以是全部、无日期或指定日期范围。

AnalysisInputs.change_reason 以实际生效的词表和配置判断是否需要重算，
返回 StaleReason 或 None。传入 None 表示读取新条件失败。
每个工作区独享一个 AnalysisCache。remember(posts, result) 以有序原文为键
保留最近八组结果，lookup(posts) 返回匹配的分析结果，未命中时返回 None。
retain(posts) 在移除原文后淘汰包含已移除内容的缓存。

>>> from wordkeep.domain.wordlists import WordListSnapshot
>>> original = AnalysisInputs(lists=WordListSnapshot(" 拾言 "))
>>> trimmed = AnalysisInputs(lists=WordListSnapshot("拾言"))
>>> original.change_reason(trimmed) is None
True
>>> original.change_reason(AnalysisInputs()) is StaleReason.WORD_LISTS
True
>>> original.change_reason(None) is StaleReason.UNREADABLE
True
"""

from wordkeep.domain.analysis.cache import AnalysisCache
from wordkeep.domain.analysis.inputs import (
    MAX_MIN_OCCURRENCES,
    AnalysisInputs,
    AnalysisRequest,
    StaleReason,
)
from wordkeep.domain.sources import AnalysisScope

__all__ = [
    "MAX_MIN_OCCURRENCES",
    "AnalysisCache",
    "AnalysisInputs",
    "AnalysisRequest",
    "AnalysisScope",
    "StaleReason",
]
