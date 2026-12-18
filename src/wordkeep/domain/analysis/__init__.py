"""描述分析请求、结果有效性与工作区内的结果复用。

AnalysisInputs 冻结筛选配置、两张词表和每批句数。AnalysisRequest 绑定输入
代次、范围、有序正文与年度标记。AnalysisScope 可以是日期范围或文章集合版本。

AnalysisInputs.change_reason 以实际生效的词表和配置判断是否需要重算，
返回 StaleReason 或 None。
每个工作区独享一个 AnalysisCache，以有序原文为键，保留最近八组结果。
"""

from wordkeep.domain.analysis.cache import AnalysisCache
from wordkeep.domain.analysis.inputs import (
    AnalysisInputs,
    AnalysisRequest,
    AnalysisScope,
    StaleReason,
)

__all__ = [
    "AnalysisCache",
    "AnalysisInputs",
    "AnalysisRequest",
    "AnalysisScope",
    "StaleReason",
]
