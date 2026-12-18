"""按文档顺序分句、对齐标注结果并汇总词频。"""

import html
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import zip_longest

from wordkeep.engines.analysis.candidates import Lexicon, candidates
from wordkeep.engines.analysis.types import (
    AnalysisConfig,
    AnalysisResult,
    Annotator,
    Post,
    Source,
    Term,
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


@dataclass
class _Stats:
    """累计单个词的出现次数，分别对例句和文档标识去重。"""

    occurrences: int = 0
    posts: set[str] = field(default_factory=set)
    sources: set[Source] = field(default_factory=set)
    examples: list[str] = field(default_factory=list)
    example_post_ids: list[str] = field(default_factory=list)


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
    words = word_lists.dictionary | word_lists.stopwords
    lexicon = Lexicon(words)
    ids: set[str] = set()
    post_ids: list[str] = []
    sentences: list[str] = []
    for post in posts:
        if not isinstance(post.id, str) or not post.id.strip():
            raise ValueError("post id must be nonempty text")
        if not isinstance(post.text, str):
            raise ValueError(f"post {post.id!r}: text must be a string")
        if post.id in ids:
            raise ValueError(f"duplicate post id: {post.id}")
        ids.add(post.id)
        for sentence in _sentences(post.text):
            post_ids.append(post.id)
            sentences.append(sentence)
    if not sentences:
        return AnalysisResult((), len(ids), 0)

    stats: dict[str, _Stats] = {}
    annotations = annotator.annotate(sentences, words)
    # 保留较长一侧的尾项，确保多返回或漏返回的句子都能被发现。
    for post_id, text, annotation in zip_longest(post_ids, sentences, annotations):
        if post_id is None or text is None or annotation is None:
            raise ValueError("annotation count does not match sentence count")
        if annotation.text != text:
            raise ValueError("annotation order does not match input sentences")
        for candidate in candidates(
            annotation, lexicon, word_lists, config.min_word_length
        ):
            entry = stats.setdefault(candidate.text, _Stats())
            entry.occurrences += 1
            entry.posts.add(post_id)
            entry.sources.add(candidate.source)
            if len(entry.examples) < config.max_examples and text not in entry.examples:
                entry.examples.append(text)
                entry.example_post_ids.append(post_id)
    terms = tuple(
        Term(
            text,
            entry.occurrences,
            len(entry.posts),
            frozenset(entry.sources),
            tuple(entry.examples),
            tuple(entry.example_post_ids),
            frozenset(entry.posts),
        )
        for text, entry in sorted(
            stats.items(), key=lambda pair: (-pair[1].occurrences, pair[0])
        )
        if entry.occurrences >= config.min_occurrences or text in word_lists.dictionary
    )
    return AnalysisResult(terms, len(ids), len(sentences))
