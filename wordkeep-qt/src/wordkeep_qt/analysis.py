"""In-memory analysis results scoped to one import and one analysis configuration."""

from collections import OrderedDict
from dataclasses import dataclass

from wordkeep_backend import AnalysisConfig, AnalysisResult, Post, load_word_list

from .posts import AnalysisRange


@dataclass(frozen=True, slots=True)
class AnalysisInputs:
    config: AnalysisConfig
    dictionary: frozenset[str]
    stopwords: frozenset[str]

    @classmethod
    def read(cls, config: AnalysisConfig) -> AnalysisInputs:
        return cls(
            config,
            load_word_list(config.dictionary_path),
            load_word_list(config.stopwords_path),
        )


class AnalysisSession:
    """Share immutable results, leaving the two views' selection and paging separate."""

    CACHE_SIZE = 8

    def __init__(self) -> None:
        self.inputs: AnalysisInputs | None = None
        self.display_inputs: AnalysisInputs | None = None
        self.changes = ""
        self.period: AnalysisRange | None = None
        self._results: OrderedDict[tuple[Post, ...], AnalysisResult] = OrderedDict()

    def reset(self, inputs: AnalysisInputs | None = None) -> None:
        self.inputs = inputs
        self.period = None
        self.changes = ""
        self.clear_cache()

    def clear_cache(self) -> None:
        self._results.clear()

    def configure(self, inputs: AnalysisInputs) -> bool:
        if inputs == self.inputs:
            return False
        self.reset(inputs)
        return True

    def is_current(
        self, period: AnalysisRange | None, result: AnalysisResult | None
    ) -> bool:
        return period is not None and result is not None and self.period == period

    def stale_reason(self) -> str:
        before, after = self.display_inputs, self.inputs
        if not after:
            return "分析设置或词表读取失败"
        if not before or before == after:
            return "分析时段已改变" if self.period else "分析设置已更新"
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
        period: AnalysisRange | None,
        previous: AnalysisResult | None,
        result: AnalysisResult,
    ) -> None:
        self.period = period
        self.display_inputs = self.inputs
        self.changes = ""
        if previous is None:
            return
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
        self.changes = " · ".join(parts)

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


def result_summary(result: AnalysisResult | None, fresh: bool) -> dict:
    terms = result.terms if result else ()
    headline = ""
    if result and terms and result.post_count and fresh:
        first = terms[0]
        share = first.document_count / result.post_count
        percentage = f"{share:.1%}" if share >= 0.001 else "不到 0.1%"
        headline = f"「{first.text}」出现在 {percentage} 的博文中。"
    return dict(
        headline=headline,
        analyzed=result is not None,
        numTerms=f"{len(terms):,}" if result else "—",
        topTerms=[
            dict(word=t.text, count=t.occurrences, docs=t.document_count)
            for t in terms[:5]
        ]
        if fresh
        else [],
        hasTerms=bool(terms),
        stale=result is not None and not fresh,
    )
