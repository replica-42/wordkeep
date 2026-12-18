"""描述分析输入、结果归属、过期原因和重算前后的变化。"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from wordkeep.engines.analysis import AnalysisConfig, AnalysisResult, Post

from .timeline import AnalysisRange
from .wordlists import WordListSnapshot

# 带日期的记录按范围识别，普通文章按集合版本识别。
type AnalysisScope = AnalysisRange | int


class StaleReason(StrEnum):
    """旧结果与当前输入不再匹配的原因。"""

    UNREADABLE = "unreadable"
    SOURCE = "source_changed"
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


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    """记录提交推理时的输入和版本，年度结果与主词频表各自校验范围。"""

    version: int
    scope: AnalysisScope
    inputs: AnalysisInputs
    posts: tuple[Post, ...]
    annual: bool = False


class ResultCache(Protocol):
    """约定每个工作区独享的结果缓存，调用方负责选择存储方式。"""

    def lookup(self, posts: tuple[Post, ...]) -> AnalysisResult | None:
        """按有序原文查找同一版本的分析结果。"""
        ...

    def remember(self, posts: tuple[Post, ...], result: AnalysisResult) -> None:
        """保存已完成且仍匹配当前输入的结果。"""
        ...

    def clear(self) -> None:
        """输入版本改变时清空旧条目。"""
        ...


@dataclass(frozen=True, slots=True)
class AnalysisDiff:
    """记录相同原文重算后新增、排除和出现次数改变的词。"""

    added: frozenset[str]
    removed: frozenset[str]
    changed: frozenset[str]

    @classmethod
    def between(cls, old: AnalysisResult, new: AnalysisResult) -> AnalysisDiff:
        """按词语比较两份结果，忽略排名变化。"""
        before, after = old.frequencies, new.frequencies
        return cls(
            frozenset(after.keys() - before.keys()),
            frozenset(before.keys() - after.keys()),
            frozenset(
                word
                for word in before.keys() & after.keys()
                if before[word] != after[word]
            ),
        )


@dataclass(frozen=True, slots=True)
class AnalysisDisplay:
    """主词频表正在显示的结果及其原始输入，供过期判断与前后比较。"""

    request: AnalysisRequest
    result: AnalysisResult

    def stale_reason(
        self, inputs: AnalysisInputs | None, version: int, scope: AnalysisScope | None
    ) -> StaleReason | None:
        """先判断读取与词表变化，再区分筛选参数、文章和时段变化。"""
        if inputs is None:
            return StaleReason.UNREADABLE
        if self.request.inputs.lists.words != inputs.lists.words:
            return StaleReason.WORD_LISTS
        if self.request.version != version:
            return StaleReason.SETTINGS
        if self.request.scope != scope:
            return (
                StaleReason.SOURCE
                if isinstance(self.request.scope, int)
                else StaleReason.PERIOD
            )
        return None
