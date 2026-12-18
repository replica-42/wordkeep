"""冻结分析使用的范围、参数、词表和有序原文。"""

from dataclasses import dataclass
from enum import StrEnum

from wordkeep.domain.sources import AnalysisRange
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.engines.analysis import AnalysisConfig, Post

# 带日期的记录按范围识别，普通文章按集合版本识别。
type AnalysisScope = AnalysisRange | int


class StaleReason(StrEnum):
    """提示用户当前需要重新分析的原因。"""

    UNREADABLE = "unreadable"
    PERIOD = "period_changed"
    SETTINGS = "settings_changed"
    WORD_LISTS = "word_lists_changed"


@dataclass(frozen=True, slots=True)
class AnalysisInputs:
    """冻结一次推理的筛选条件、原始词表与每批句数。"""

    config: AnalysisConfig = AnalysisConfig()
    lists: WordListSnapshot = WordListSnapshot()
    batch_size: int = 32

    def __post_init__(self) -> None:
        """在使用缓存或调度推理前校验批量和词表。"""
        if type(self.batch_size) is not int or not 1 <= self.batch_size <= 2**53 - 1:
            raise ValueError("每批处理句数必须是正整数")
        if self.config.min_occurrences > 2**53 - 1:
            raise ValueError("最少出现次数超出可保存的范围")
        _ = self.lists.words

    def change_reason(self, updated: AnalysisInputs | None) -> StaleReason | None:
        """以生效的词条和分析参数判断是否需要重算，忽略文件的排版变化。"""
        if updated is None:
            return StaleReason.UNREADABLE
        if self.lists.words != updated.lists.words:
            return StaleReason.WORD_LISTS
        if self.config != updated.config or self.batch_size != updated.batch_size:
            return StaleReason.SETTINGS
        return None


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    """记录提交推理时的输入和版本，年度结果与主词频表各自校验范围。"""

    version: int
    scope: AnalysisScope
    inputs: AnalysisInputs
    posts: tuple[Post, ...]
    annual: bool = False
