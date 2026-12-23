"""按文档顺序分句、对齐标注结果并汇总词频。"""

import html
import re
from collections.abc import Iterable, Mapping
from concurrent.futures import CancelledError
from dataclasses import dataclass, field
from threading import Event

from wordkeep.engines.analysis.candidates import Lexicon, candidates
from wordkeep.engines.analysis.types import (
    AnalysisConfig,
    AnalysisResult,
    Annotator,
    DocumentStatistics,
    Post,
    Source,
    Term,
    WordCount,
    WordLists,
)


def _sentences(text: str) -> list[str]:
    """清理 HTML，在链接、换行和句末标点处分句，保留句末标点。

    >>> _sentences("<p>散步。</p>喝咖啡！https://example.org/书店")
    ['散步。', '喝咖啡！', '书店']
    """
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"https?://[^\s\u4e00-\u9fff<>]+", "\n", text)
    return [s.strip() for s in re.split(r"(?<=[。！？!?])|\n+", text) if s.strip()]


# 同一词可同时来自多种识别途径。只给最终词频表构造来源集合。
_BITS: dict[Source, int] = {"pos": 1, "entity": 2, "dictionary": 4}


def analyze_documents(
    posts: Iterable[Post],
    config: AnalysisConfig,
    *,
    word_lists: WordLists,
    annotator: Annotator,
) -> dict[str, DocumentStatistics]:
    """按原文切分统计，跨篇批量标注。最少出现次数留到范围汇总时判断。"""
    words = word_lists.dictionary | word_lists.stopwords
    lexicon = Lexicon(words)
    lengths: dict[str, int] = {}
    sentences: list[str] = []
    for post in posts:
        if not isinstance(post.id, str) or not post.id.strip():
            raise ValueError("post id must be nonempty text")
        if not isinstance(post.text, str):
            raise ValueError(f"post {post.id!r}: text must be a string")
        if post.id in lengths:
            raise ValueError(f"duplicate post id: {post.id}")
        parts = _sentences(post.text)
        lengths[post.id] = len(parts)
        sentences.extend(parts)

    annotations = iter(annotator.annotate(sentences, words) if sentences else ())
    # 临时表随本次调用释放，重复的不可变条目由各篇共享。
    shared: dict[WordCount, WordCount] = {}
    result: dict[str, DocumentStatistics] = {}
    offset = 0
    for key, size in lengths.items():
        counts: dict[str, tuple[int, int]] = {}
        examples: dict[str, list[str]] = {}
        for index in range(offset, offset + size):
            text = sentences[index]
            annotation = next(annotations, None)
            if annotation is None:
                raise ValueError("annotation count does not match sentence count")
            if annotation.text != text:
                raise ValueError("annotation order does not match input sentences")
            for candidate in candidates(
                annotation, lexicon, word_lists, config.min_word_length
            ):
                word = candidate.text
                count, mask = counts.get(word, (0, 0))
                counts[word] = count + 1, mask | _BITS[candidate.source]
                if config.max_examples:
                    lines = examples.setdefault(word, [])
                    if len(lines) < config.max_examples and text not in lines:
                        lines.append(text)
        offset += size
        terms = []
        for word, (count, mask) in counts.items():
            row = (word, count, mask)
            terms.append(shared.setdefault(row, row))
        result[key] = DocumentStatistics(
            size, tuple(terms), tuple(tuple(lines) for lines in examples.values())
        )
    if next(annotations, None) is not None:
        raise ValueError("annotation count does not match sentence count")
    return result


@dataclass(slots=True)
class _Stats:
    """合并同一词的次数和来源，按原文顺序保留例句及其首个出处。"""

    occurrences: int = 0
    mask: int = 0
    posts: set[str] = field(default_factory=set)
    examples: dict[str, str] = field(default_factory=dict)


def aggregate(
    documents: Mapping[str, DocumentStatistics],
    config: AnalysisConfig,
    *,
    word_lists: WordLists,
    cancelled: Event | None = None,
) -> AnalysisResult:
    """按映射顺序汇总同一分词条件下的原文，允许调整最少出现次数。

    >>> docs = {key: DocumentStatistics(1, (("咖啡", 1, 1),)) for key in "ab"}
    >>> aggregate(docs, AnalysisConfig(), word_lists=WordLists()).frequencies
    {'咖啡': 2}
    """
    stats: dict[str, _Stats] = {}
    sentences = 0
    for key, doc in documents.items():
        if cancelled is not None and cancelled.is_set():
            raise CancelledError
        sentences += doc.sentence_count
        for index, (word, count, mask) in enumerate(doc.terms):
            entry = stats.get(word)
            if entry is None:
                entry = stats[word] = _Stats()
            entry.occurrences += count
            entry.mask |= mask
            entry.posts.add(key)
            if doc.examples and len(entry.examples) < config.max_examples:
                for line in doc.examples[index]:
                    entry.examples.setdefault(line, key)
                    if len(entry.examples) == config.max_examples:
                        break

    terms = []
    # 逐词释放可变的命中集合，避免在构造最终结果时同时保留两份完整索引。
    while stats:
        if cancelled is not None and cancelled.is_set():
            raise CancelledError
        word, entry = stats.popitem()
        if (
            entry.occurrences < config.min_occurrences
            and word not in word_lists.dictionary
        ):
            continue
        terms.append(
            Term(
                word,
                entry.occurrences,
                len(entry.posts),
                frozenset(name for name, bit in _BITS.items() if entry.mask & bit),
                tuple(entry.examples),
                tuple(entry.examples.values()),
                frozenset(entry.posts),
            )
        )
    terms.sort(key=lambda term: (-term.occurrences, term.text))
    return AnalysisResult(tuple(terms), len(documents), sentences)


def analyze(
    posts: Iterable[Post],
    config: AnalysisConfig,
    *,
    word_lists: WordLists,
    annotator: Annotator,
) -> AnalysisResult:
    """从一组文档提取词语，统计出现次数、覆盖篇数和例句。

    按 posts 的顺序分句，将两类词表合并后交给 annotator。统计时根据
    word_lists 区分个人词典和停用词，按 config 筛选词语、限制例句数。
    结果按出现次数降序排列，同频词按文本升序排列。

    文档标识重复、原文类型错误或标注数量、顺序与输入不符时抛出 ValueError。

    下面用一个将整句标为名词的标注器演示重复句的统计方式。

    >>> from wordkeep.engines.analysis import AnnotatedSentence, Token
    >>> class Nouns:
    ...     def annotate(self, sentences, dictionary):
    ...         for text in sentences:
    ...             yield AnnotatedSentence(text, (Token(text, "NN"),))
    >>> result = analyze(
    ...     [Post("a", "咖啡。咖啡。"), Post("b", "咖啡。")],
    ...     AnalysisConfig(),
    ...     word_lists=WordLists(),
    ...     annotator=Nouns(),
    ... )
    >>> result.frequencies
    {'咖啡': 3}
    >>> result.terms[0].document_count, result.terms[0].examples
    (2, ('咖啡。',))
    """
    documents = analyze_documents(
        posts, config, word_lists=word_lists, annotator=annotator
    )
    return aggregate(documents, config, word_lists=word_lists)
