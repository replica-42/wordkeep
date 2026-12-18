"""管理两张词表的原始文本、实际生效的词语及待确认的修改。"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property
from io import StringIO
from types import MappingProxyType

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

    def edited(self, changes: Mapping[str, Membership]) -> WordListSnapshot:
        """按调整顺序移动词语，保留其他行的顺序、缩进和原始换行。"""
        result = self.cleaned
        # 重新分析可能已读到其他编辑器写入的目标归属，保留这些词的原位置。
        changed = {
            word: Membership(target)
            for word, target in changes.items()
            if self.membership(word) != target
        }
        affected = frozenset(changed)
        for kind in (Membership.DICTIONARY, Membership.STOPWORDS):
            result = result._without(kind, affected)
            additions = [word for word, target in changed.items() if target == kind]
            if additions:
                kept = result._value(kind)
                newline = "\r\n" if "\r\n" in self._value(kind) else "\n"
                if kept.removeprefix(BOM) and not kept.endswith(("\n", "\r")):
                    kept += newline
                result = replace(
                    result, **{kind: kept + "".join(w + newline for w in additions)}
                )
        return result


class WordEdits:
    """记录词频表的批量调整，每次操作可整批撤销。"""

    def __init__(self) -> None:
        """创建空草稿，首次调整时绑定分析所用的原文件。"""
        self._base: WordListSnapshot | None = None
        self._pending: dict[str, Membership] = {}
        self._history: list[dict[str, Membership]] = []

    @property
    def pending(self) -> Mapping[str, Membership]:
        """按操作顺序提供待保存的目标归属。"""
        return MappingProxyType(self._pending)

    def rebase(self, base: WordListSnapshot) -> None:
        """完成重新分析后，后续修改以最新文件为准，保留未保存的意图。"""
        self._base = base

    def stage(self, words: Iterable[str], target: Membership) -> None:
        """将选中的词移到同一目标，恢复原归属即取消该词的待保存修改。"""
        if self._base is None:
            raise ValueError("请先分析正文")
        target = Membership(target)
        updated = self._pending.copy()
        for word in (words,) if isinstance(words, str) else words:
            if not word or word.strip() != word or any(ord(c) < 32 for c in word):
                raise ValueError("词条格式无效")
            if self._base.membership(word) == target:
                updated.pop(word, None)
            else:
                updated[word] = target
        if updated != self._pending:
            self._history.append(self._pending)
            self._pending = updated

    def remove(self, word: str) -> None:
        """撤销一个词的待保存修改。"""
        if word in self._pending:
            self._history.append(self._pending)
            self._pending = self._pending.copy()
            del self._pending[word]

    def undo(self) -> None:
        """恢复最近一次修改前的整批草稿。"""
        if self._history:
            self._pending = self._history.pop()

    def discard(self) -> None:
        """清空草稿和撤销记录，保留当前分析使用的词表。"""
        self._pending = {}
        self._history.clear()

    def prepare(self) -> tuple[WordListSnapshot, WordListSnapshot]:
        """返回需要核对的原文件和待保存内容，写入成功后由调用方清空草稿。"""
        if not self._pending or self._base is None:
            raise ValueError("没有待保存的词条")
        return self._base, self._base.edited(self._pending)
