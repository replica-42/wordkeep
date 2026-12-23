"""冻结分析使用的范围、参数、词表和有序原文。"""

from dataclasses import dataclass
from enum import StrEnum

from wordkeep.domain.sources import AnalysisScope
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.engines.analysis import AnalysisConfig, Post

# Qt 的数字输入和 JSON 客户端都能精确表示的最大整数。
MAX_MIN_OCCURRENCES = 2**53 - 1


class StaleReason(StrEnum):
    """提示用户当前需要重新分析的原因。"""

    UNREADABLE = "unreadable"
    SETTINGS = "settings_changed"
    WORD_LISTS = "word_lists_changed"


@dataclass(frozen=True, slots=True)
class AnalysisInputs:
    """冻结影响分析结果的筛选条件与原始词表。"""

    config: AnalysisConfig = AnalysisConfig()
    lists: WordListSnapshot = WordListSnapshot()

    def __post_init__(self) -> None:
        """在使用缓存或调度推理前校验筛选条件和词表。"""
        if self.config.min_occurrences > MAX_MIN_OCCURRENCES:
            raise ValueError("最少出现次数超出可保存的范围")
        _ = self.lists.words

    def can_reuse_statistics(self, updated: AnalysisInputs) -> bool:
        """分词条件和例句采集规则一致时可以复用，次数门槛只影响范围汇总。"""
        return (
            self.lists.words == updated.lists.words
            and self.config.min_word_length == updated.config.min_word_length
            and self.config.max_examples == updated.config.max_examples
        )

    def change_reason(self, updated: AnalysisInputs | None) -> StaleReason | None:
        """以生效的词条和分析参数判断是否需要重算，忽略文件的排版变化。"""
        if updated is None:
            return StaleReason.UNREADABLE
        if self.lists.words != updated.lists.words:
            return StaleReason.WORD_LISTS
        if self.config != updated.config:
            return StaleReason.SETTINGS
        return None


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    """版本包含工作台标识、来源版本和本次主分析或年度分析的版本。"""

    version: tuple[str, int, int]
    scope: AnalysisScope
    inputs: AnalysisInputs
    posts: tuple[Post, ...]
    annual: bool = False
