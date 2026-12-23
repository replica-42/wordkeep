"""定义分词引擎、标注器和调用方之间交换的数据。"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

type Source = Literal["dictionary", "entity", "pos"]


@dataclass(frozen=True, slots=True)
class AnalysisConfig:
    """控制最短词长、最低出现次数和每个词保留的不同例句数。

    个人词典中的词可跳过前两项限制。将 max_examples 设为 0 可关闭例句收集。

    >>> AnalysisConfig(min_occurrences=0)
    Traceback (most recent call last):
        ...
    ValueError: min_occurrences must be a positive integer
    """

    min_word_length: int = 2
    min_occurrences: int = 2
    max_examples: int = 3

    def __post_init__(self) -> None:
        """要求词长和次数为正整数，例句数为非负整数。"""
        for name in ("min_word_length", "min_occurrences"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if type(self.max_examples) is not int or self.max_examples < 0:
            raise ValueError("max_examples must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class WordLists:
    """保存一次分析使用的词表快照，重名词以个人词典为准。

    >>> words = WordLists(frozenset({"拾言"}), frozenset({"拾言", "今天"}))
    >>> sorted(words.stopwords)
    ['今天']
    """

    dictionary: frozenset[str] = frozenset()
    stopwords: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        """冻结调用方传入的集合，从停用词中移除个人词典已有的词。"""
        dictionary = frozenset(self.dictionary)
        object.__setattr__(self, "dictionary", dictionary)
        object.__setattr__(self, "stopwords", frozenset(self.stopwords) - dictionary)


@dataclass(frozen=True, slots=True)
class Post:
    """一篇待分析的原文，id 在同一次分析中必须唯一。"""

    id: str
    text: str


@dataclass(frozen=True, slots=True)
class Token:
    """带词性的分词结果，start 和 end 表示句内字符区间 [start, end)。"""

    text: str
    pos: str
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True, slots=True)
class Entity:
    """命名实体，区间 [start, end) 按所在句子的词序号计数。"""

    text: str
    label: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class AnnotatedSentence:
    """一条原句及其有序的分词和实体标注。"""

    text: str
    tokens: tuple[Token, ...]
    entities: tuple[Entity, ...] = ()

    def __post_init__(self) -> None:
        """检查词语非空且实体范围落在当前句子的词序列内。"""
        if any(not token.text for token in self.tokens):
            raise ValueError("annotation contains an empty token")
        for entity in self.entities:
            if not 0 <= entity.start < entity.end <= len(self.tokens):
                raise ValueError(f"invalid entity span: {entity}")


class Annotator(Protocol):
    """约定分词引擎消费标注结果的顺序和数量。"""

    def annotate(
        self, sentences: Sequence[str], dictionary: frozenset[str]
    ) -> Iterable[AnnotatedSentence]:
        """按输入顺序为每句返回一份标注，保留重复句及原文。

        dictionary 包含个人词典和停用词。两类词都参与分词，便于后续整词筛选。
        """
        ...


type WordCount = tuple[str, int, int]


@dataclass(frozen=True, slots=True)
class DocumentStatistics:
    """单篇原文的统计，包含只出现一次的词，空篇也有条目。

    terms 中每项依次为词语、次数、来源位集合。启用例句时 examples
    与 terms 按下标对应。工作台通过原文标识回查，省略全部例句。
    """

    sentence_count: int
    terms: tuple[WordCount, ...]
    examples: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class Term:
    """记录一个词的出现总次数、覆盖篇数和来源。

    examples 按首次出现顺序去重，example_post_ids 与例句一一对应。
    post_ids 包含所有命中文档的标识，即使例句已达到保留上限。
    """

    text: str
    occurrences: int
    document_count: int
    sources: frozenset[Source]
    examples: tuple[str, ...]
    example_post_ids: tuple[str, ...] = ()
    post_ids: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """按出现次数降序排列的词语及本次分析的文档数、句子数。"""

    terms: tuple[Term, ...]
    post_count: int
    sentence_count: int

    @property
    def frequencies(self) -> dict[str, int]:
        """返回以出现总次数为权重的词频表，可直接用于生成词云。"""
        return {term.text: term.occurrences for term in self.terms}
