"""In-memory analysis results scoped to one import and one analysis configuration."""

from collections import OrderedDict
from dataclasses import dataclass
from enum import StrEnum

from wordkeep_backend import AnalysisConfig, AnalysisResult, Post

from .posts import AnalysisRange
from .word_lists import WordListSnapshot

# An article collection has a revision number instead of a date range.
type AnalysisScope = AnalysisRange | int


@dataclass(frozen=True, slots=True)
class AnalysisInputs:
    config: AnalysisConfig
    lists: WordListSnapshot

    @property
    def dictionary(self) -> frozenset[str]:
        return self.lists.words[0]

    @property
    def stopwords(self) -> frozenset[str]:
        return self.lists.words[1]


class StaleReason(StrEnum):
    UNREADABLE = "unreadable"
    SOURCE = "source_changed"
    PERIOD = "period_changed"
    SETTINGS = "settings_changed"
    WORD_LISTS = "word_lists_changed"


class AnalysisSession:
    """Share immutable results, leaving the two views' selection and paging separate."""

    CACHE_SIZE = 8

    def __init__(self) -> None:
        self.revision = 0
        self.inputs: AnalysisInputs | None = None
        self.display_inputs: AnalysisInputs | None = None
        self.period: AnalysisScope | None = None
        self._results: OrderedDict[tuple[Post, ...], AnalysisResult] = OrderedDict()

    def reset(self, inputs: AnalysisInputs | None = None) -> None:
        self.revision += 1
        self.inputs = inputs
        self.period = None
        self.clear_cache()

    def clear_cache(self) -> None:
        self._results.clear()

    def configure(self, inputs: AnalysisInputs) -> bool:
        if inputs == self.inputs:
            return False
        self.reset(inputs)
        return True

    def is_current(
        self, period: AnalysisScope | None, result: AnalysisResult | None
    ) -> bool:
        return period is not None and result is not None and self.period == period

    def stale_reason(self) -> StaleReason:
        before, after = self.display_inputs, self.inputs
        if not after:
            return StaleReason.UNREADABLE
        if before and before.lists.words != after.lists.words:
            return StaleReason.WORD_LISTS
        if isinstance(self.period, int):
            return StaleReason.SOURCE
        return StaleReason.PERIOD if self.period else StaleReason.SETTINGS

    def stale_message(self, reason: StaleReason | None) -> str:
        if reason is None:
            return ""
        if reason != StaleReason.WORD_LISTS:
            return {
                StaleReason.UNREADABLE: "分析设置或词表读取失败",
                StaleReason.SOURCE: "文章已变更",
                StaleReason.PERIOD: "分析时段已改变",
                StaleReason.SETTINGS: "分析设置已更新",
            }[reason]
        before, after = self.display_inputs, self.inputs
        assert before and after
        changes = []
        for name, old, new in (
            ("停用词", before.stopwords, after.stopwords),
            ("个人词典", before.dictionary, after.dictionary),
        ):
            if new - old:
                changes.append(f"{name}新增 {len(new - old)} 个词")
            if old - new:
                changes.append(f"{name}移除 {len(old - new)} 个词")
        return "，".join(changes) or "分析设置已更新"

    def display(
        self,
        period: AnalysisScope | None,
        previous: AnalysisResult | None,
        result: AnalysisResult,
    ) -> str:
        """Record the displayed inputs and return feedback for this analysis only."""
        self.revision += 1
        self.period = period
        self.display_inputs = self.inputs
        if previous is None:
            return ""
        old, new = previous.frequencies, result.frequencies
        added, removed = new.keys() - old.keys(), old.keys() - new.keys()
        parts = []
        if removed:
            parts.append(
                f"已排除「{next(iter(removed))}」"
                if len(removed) == 1
                else f"已排除 {len(removed)} 个词"
            )
        if added:
            parts.append(f"新增 {len(added)} 个词")
        if changes := sum(old[w] != new[w] for w in old.keys() & new.keys()):
            parts.append(f"{changes} 个词次数变化")
        parts.append(f"{len(old):,} → {len(new):,} 个词" if parts else "词频无变化")
        return " · ".join(parts)

    def lookup(self, entries: tuple[Post, ...]) -> AnalysisResult | None:
        # The year and a date filter can cover the same posts with different
        # endpoints. Order matters because it determines which examples are kept.
        result = self._results.get(entries)
        if result is not None:
            self._results.move_to_end(entries)
        return result

    def remember(self, entries: tuple[Post, ...], result: AnalysisResult) -> None:
        self._results[entries] = result
        self._results.move_to_end(entries)
        if len(self._results) > self.CACHE_SIZE:
            self._results.popitem(last=False)
