"""管理两张词表的原文、词语归属与有效词条。"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property
from io import StringIO

from wordkeep.engines.analysis import WordLists

BOM = "\ufeff"


class Membership(StrEnum):
    """词语在工作区的唯一归属，普通词不写入文件。"""

    DICTIONARY = "dictionary"
    STOPWORDS = "stopwords"
    NORMAL = "normal"


def parse_word_list(text: str) -> frozenset[str]:
    r"""逐行读取词条，移除开头的 BOM、行首尾空白、空行和重复项。

    词条内部允许空格。遇到控制字符时抛出 ValueError，并指出原始行号。

    >>> sorted(parse_word_list("\ufeff  上海 图书馆 \r\n\n咖啡\n咖啡"))
    ['上海 图书馆', '咖啡']
    >>> parse_word_list("拾言\n\n上海\t图书馆")
    Traceback (most recent call last):
        ...
    ValueError: word list entry 3 contains a control character
    """
    values = StringIO(text.removeprefix("\ufeff"), newline=None)
    result = set()
    for number, value in enumerate(values, 1):
        word = value.strip()
        if any(ord(char) < 32 for char in word):
            raise ValueError(f"word list entry {number} contains a control character")
        if word:
            result.add(word)
    return frozenset(result)


@dataclass(frozen=True)
class WordListSnapshot:
    r"""保留两份文件的原始内容，解析时遵循个人词典优先规则。

    >>> source = WordListSnapshot("拾言\n", "拾言\n今天\n")
    >>> sorted(source.duplicates), sorted(source.words.stopwords)
    (['拾言'], ['今天'])
    >>> source.cleaned.stopwords
    '今天\n'
    """

    dictionary: str = ""
    stopwords: str = ""

    @cached_property
    def _raw(self) -> tuple[frozenset[str], frozenset[str]]:
        """分别解析两份词表，保留处理跨表重复前的词条集合。"""
        return parse_word_list(self.dictionary), parse_word_list(self.stopwords)

    @cached_property
    def words(self) -> WordLists:
        """返回两张互斥的词表，供分词引擎直接使用。"""
        return WordLists(*self._raw)

    @cached_property
    def duplicates(self) -> frozenset[str]:
        """返回旧文件中同时出现在两张表里的词。"""
        return self._raw[0] & self._raw[1]

    def validate_for_save(self) -> None:
        """校验两张表的所有行，并要求每个词只在一张表中出现。"""
        if self.duplicates:
            raise ValueError("同一个词只能保存在一张词表中。")

    def membership(self, word: str) -> Membership:
        """查询词语实际生效的归属。"""
        if word in self.words.dictionary:
            return Membership.DICTIONARY
        if word in self.words.stopwords:
            return Membership.STOPWORDS
        return Membership.NORMAL

    def _value(self, kind: Membership) -> str:
        """按归属读取原始文本，普通词没有对应的词表文件。"""
        if kind == Membership.DICTIONARY:
            return self.dictionary
        if kind == Membership.STOPWORDS:
            return self.stopwords
        raise ValueError("普通词没有独立词表")

    def text(self, kind: Membership) -> str:
        """返回编辑器文本，去除 BOM 并统一使用换行符 LF。"""
        return (
            self._value(kind)
            .removeprefix(BOM)
            .replace("\r\n", "\n")
            .replace("\r", "\n")
        )

    def _without(self, kind: Membership, removed: frozenset[str]) -> WordListSnapshot:
        """删除指定词条所在行，保留其他行的换行符和文件开头的 BOM。"""
        if not removed:
            return self
        value = self._value(kind)
        lines = value.removeprefix(BOM).splitlines(keepends=True)
        kept = "".join(line for line in lines if line.strip() not in removed)
        if value.startswith(BOM):
            kept = BOM + kept
        return replace(self, **{kind: kept})

    @property
    def cleaned(self) -> WordListSnapshot:
        """生成清除跨表重复词的快照，原文件在确认前保持不变。"""
        return self._without(Membership.STOPWORDS, self.duplicates)

    def replace_list(
        self, kind: Membership, text: str
    ) -> tuple[WordListSnapshot, frozenset[str]]:
        """整表替换时沿用文件的 BOM 和换行方式，同时返回需要确认的移入词。"""
        updated = self.cleaned
        value = text.removeprefix(BOM).replace("\r\n", "\n").replace("\r", "\n")
        if updated.text(kind) != value:
            original = self._value(kind)
            if "\r\n" in original:
                value = value.replace("\n", "\r\n")
            if original.startswith(BOM):
                value = BOM + value
            updated = replace(updated, **{kind: value})
        moves = updated.duplicates
        other = (
            Membership.STOPWORDS
            if kind == Membership.DICTIONARY
            else Membership.DICTIONARY
        )
        return updated._without(other, moves), moves

    def memberships(self, words: Iterable[str]) -> dict[str, Membership]:
        """整批校验词条，按首次出现顺序返回各词当前的生效归属。

        >>> source = WordListSnapshot("拾言")
        >>> source.memberships(["拾言", "散步", "拾言"]) == {
        ...     "拾言": Membership.DICTIONARY,
        ...     "散步": Membership.NORMAL,
        ... }
        True
        """
        selected: dict[str, Membership] = {}
        for word in (words,) if isinstance(words, str) else words:
            if (
                not isinstance(word, str)
                or not word
                or word.startswith(BOM)
                or word.strip() != word
                or any(ord(c) < 32 for c in word)
            ):
                raise ValueError("词条格式无效")
            if word not in selected:
                selected[word] = self.membership(word)
        if not selected:
            raise ValueError("请选择词语")
        return selected

    def with_membership(
        self, words: Iterable[str], target: Membership
    ) -> WordListSnapshot:
        """一次设置一批词的归属，按首次出现的顺序追加，已有词保留原位置。"""
        target = Membership(target)
        current = self.memberships(words)
        changed = [word for word, kind in current.items() if kind != target]
        if not changed:
            return self
        affected = frozenset(changed)
        result = self.cleaned
        for kind in (Membership.DICTIONARY, Membership.STOPWORDS):
            result = result._without(kind, affected)
        if target == Membership.NORMAL:
            return result
        kept = result._value(target)
        newline = "\r\n" if "\r\n" in self._value(target) else "\n"
        if kept.removeprefix(BOM) and not kept.endswith(("\n", "\r")):
            kept += newline
        return replace(result, **{target: kept + "".join(w + newline for w in changed)})
