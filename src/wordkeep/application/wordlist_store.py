"""在文件原文与词表快照之间转换，提交前检查两张词表的归属。"""

from pathlib import Path

from wordkeep.domain.wordlists import WordListSnapshot, parse_word_list
from wordkeep.engines.analysis import WordLists
from wordkeep.infrastructure.storage import (
    WordListFiles,
    read_text,
    read_word_list_pair,
)


def load_word_list(path: str | Path) -> frozenset[str]:
    """解析单份词表并保留行号校验。"""
    return parse_word_list(read_text(Path(path)))


def load_word_lists(dictionary: Path, stopwords: Path) -> WordLists:
    """共同读取两张表，返回本次分析使用的词条集合。"""
    return WordListSnapshot(*read_word_list_pair(dictionary, stopwords)).words


class WordListChanged(ValueError):
    """保存基准已失效，current 是锁内读到的最新文件。"""

    def __init__(self, current: WordListSnapshot) -> None:
        """保留两份实际内容，供调用方重新确认。"""
        super().__init__("词表已更改，请重新确认。")
        self.current = current


class WordListStore:
    """在受管理的目录中读取和提交两张词表的快照。"""

    def __init__(self, folder: Path) -> None:
        """首次使用时补齐缺少的词表。"""
        self.files = WordListFiles(folder)

    def read(self) -> WordListSnapshot:
        """返回两份未经改写的原文，允许打开包含历史重复词的文件。"""
        return WordListSnapshot(*self.files.read())

    def save(self, before: WordListSnapshot, after: WordListSnapshot) -> None:
        """提交合法快照，文件已变化时将最新快照交给上层重新确认。"""
        after.validate_for_save()
        current = self.files.replace(
            (before.dictionary, before.stopwords), (after.dictionary, after.stopwords)
        )
        if current is not None:
            raise WordListChanged(WordListSnapshot(*current))
