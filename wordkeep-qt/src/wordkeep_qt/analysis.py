"""Analysis settings, validity and summary for the workbench."""

from dataclasses import dataclass

from wordkeep_backend import AnalysisConfig, AnalysisResult, load_word_list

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
    def __init__(self) -> None:
        self.inputs: AnalysisInputs | None = None
        self.period: AnalysisRange | None = None

    def reset(self, inputs: AnalysisInputs | None = None) -> None:
        self.inputs = inputs
        self.period = None

    def configure(self, inputs: AnalysisInputs) -> bool:
        if inputs == self.inputs:
            return False
        self.reset(inputs)
        return True

    def is_current(
        self, period: AnalysisRange | None, result: AnalysisResult | None
    ) -> bool:
        return period is not None and result is not None and self.period == period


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
