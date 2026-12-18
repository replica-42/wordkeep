"""处理词表、命名实体和实词之间的重叠，选出参与统计的词语。"""

from dataclasses import dataclass

from wordkeep.engines.analysis.types import AnnotatedSentence, Source, Token, WordLists

# 参与统计的 CTB 实词词性和 OntoNotes 命名实体类别。
CONTENT_POS = frozenset({"NN", "NR", "VV", "VA", "JJ", "FW"})
ENTITY_TYPES = frozenset(
    {
        "PERSON",
        "ORG",
        "GPE",
        "LOC",
        "FAC",
        "PRODUCT",
        "EVENT",
        "WORK_OF_ART",
        "LAW",
        "LANGUAGE",
        "NORP",
    }
)
BOUNDARY_PUNCTUATION = "，。！？；：、,.!?;:（）()[]{}<>《》〈〉【】「」『』“”‘’\"'"


def strip_word_boundaries(word: str) -> str:
    """去掉词语两端的空白和标点，保留内部标点。

    >>> strip_word_boundaries(" 《拾言·日记》！ ")
    '拾言·日记'
    """
    start, end = 0, len(word)
    while start < end and (
        word[start].isspace() or word[start] in BOUNDARY_PUNCTUATION
    ):
        start += 1
    while end > start and (
        word[end - 1].isspace() or word[end - 1] in BOUNDARY_PUNCTUATION
    ):
        end -= 1
    return word[start:end]


@dataclass(frozen=True)
class Candidate:
    """待筛选的词语及来源，区间 [start, end) 按句内词序号计数。"""

    text: str
    start: int
    end: int
    source: Source


class Lexicon:
    """沿分词边界匹配完整词条，匹配时忽略空白，命中时保留词表写法。"""

    def __init__(self, words: frozenset[str]) -> None:
        """建立前缀索引，若两个词条仅空白不同则抛出 ValueError。"""
        self.words: dict[str, str] = {}
        self.prefixes: set[str] = set()
        for word in sorted(words):
            key = "".join(word.split())
            if key in self.words and self.words[key] != word:
                raise ValueError(f"ambiguous dictionary spacing: {word!r}")
            self.words[key] = word
            self.prefixes.update(key[:i] for i in range(1, len(key) + 1))

    def matches(
        self, tokens: tuple[Token, ...], dictionary: frozenset[str]
    ) -> list[Candidate]:
        """列出所有命中区间，通过 dictionary 标识优先保留的个人词条。

        >>> index = Lexicon(frozenset({"上海 图书馆"}))
        >>> tokens = (Token("上海", "NR"), Token("图书馆", "NN"))
        >>> match = index.matches(tokens, frozenset({"上海 图书馆"}))[0]
        >>> match.text, match.start, match.end
        ('上海 图书馆', 0, 2)
        """
        matches = []
        for start in range(len(tokens)):
            joined = ""
            for end in range(start, len(tokens)):
                joined += "".join(tokens[end].text.split())
                if joined not in self.prefixes:
                    break
                if joined in self.words:
                    word = self.words[joined]
                    matches.append(
                        Candidate(
                            word,
                            start,
                            end + 1,
                            "dictionary" if word in dictionary else "pos",
                        )
                    )
        return matches


def candidates(
    sentence: AnnotatedSentence,
    lexicon: Lexicon,
    words: WordLists,
    min_word_length: int,
) -> list[Candidate]:
    """选出互不重叠的词语，按其在原句中的位置返回。

    先处理个人词典，再按覆盖的词数从多到少处理其余词条和实体。
    最后对剩余位置逐词检查词性和长度。
    """
    dictionary, stopwords = words.dictionary, words.stopwords
    tokens = sentence.tokens
    spans = lexicon.matches(tokens, dictionary)
    spans.extend(
        Candidate(e.text, e.start, e.end, "entity")
        for e in sentence.entities
        if e.label in ENTITY_TYPES
    )
    # 同等优先级、同等长度时，先取实体，再取起点靠前的候选词。
    spans.sort(
        key=lambda c: (
            c.source != "dictionary",
            -(c.end - c.start),
            c.source != "entity",
            c.start,
            c.text,
        )
    )
    occupied: set[int] = set()
    selected = []
    spans.extend(Candidate(t.text, i, i + 1, "pos") for i, t in enumerate(tokens))
    for candidate in spans:
        span = set(range(candidate.start, candidate.end))
        if span & occupied:
            continue
        # 先占用整个区间，再做筛选，避免复合停用词被拆开后重新计入词频。
        occupied.update(span)
        word = strip_word_boundaries(candidate.text)
        if not word:
            continue
        if word in dictionary:
            source: Source = "dictionary"
        elif (
            word in stopwords
            or candidate.text in stopwords
            or len(word) < min_word_length
            or not any(char.isalnum() for char in word)
            or (
                candidate.source != "entity"
                and tokens[candidate.start].pos not in CONTENT_POS
            )
        ):
            continue
        else:
            source = candidate.source
        selected.append(Candidate(word, candidate.start, candidate.end, source))
    return sorted(selected, key=lambda c: c.start)
