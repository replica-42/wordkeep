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
        self.period: AnalysisRange | None = None
        self._results: OrderedDict[tuple[Post, ...], AnalysisResult] = OrderedDict()

    def reset(self, inputs: AnalysisInputs | None = None) -> None:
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
        self, period: AnalysisRange | None, result: AnalysisResult | None
    ) -> bool:
        return period is not None and result is not None and self.period == period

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
